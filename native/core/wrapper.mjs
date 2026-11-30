// Load the same lyric scheduler used by the Python Layout API.
// Pass a compiled WebAssembly.Module to reuse it across workers.
export async function createLyricEngine(module) {
    const {exports: core} = await WebAssembly.instantiate(module);

    function batch(input, inputWidth, outputWidth, invoke) {
        if (!(input instanceof Float64Array) || input.length % inputWidth !== 0) {
            throw new TypeError(`expected a Float64Array of ${inputWidth}-field records`);
        }
        const count = input.length / inputWidth;
        const outputLength = count * outputWidth;
        const source = core.kara_alloc(input.length);
        try {
            const target = core.kara_alloc(outputLength);
            try {
                new Float64Array(core.memory.buffer, source, input.length).set(input);
                const status = invoke(source, target, count);
                const values = new Float64Array(core.memory.buffer, target, outputLength).slice();
                return {values, status};
            } finally {
                core.kara_free(target, outputLength);
            }
        } finally {
            core.kara_free(source, input.length);
        }
    }

    function withBytes(size, use) {
        const words = Math.ceil(size / 8);
        const ptr = core.kara_alloc(words) >>> 0;
        try {
            return use(ptr);
        } finally {
            core.kara_free(ptr, words);
        }
    }

    // Variable-length compiler results are owned by Rust until copied out.
    function compileBytes(input, invoke) {
        return withBytes(input.length + 8, ptr => {
            new Uint8Array(core.memory.buffer, ptr, input.length).set(input);
            const sizePtr = ptr + Math.ceil(input.length / 4) * 4;
            return takeBytes(invoke(ptr, input.length, sizePtr), sizePtr);
        });
    }

    function takeBytes(output, sizePtr) {
        output >>>= 0;
        if (!output) throw new RangeError("invalid compiler input");
        const size = new DataView(core.memory.buffer).getUint32(sizePtr, true);
        try {
            return new Uint8Array(core.memory.buffer, output, size).slice();
        } finally {
            core.kara_free_bytes(output, size);
        }
    }

    function sceneValue(_key, value) {
        if (typeof value === "number" && !Number.isFinite(value)) throw new RangeError("nonfinite scene value");
        return ArrayBuffer.isView(value) ? Array.from(value) : value;
    }

    function readPlanes(output, left = 0, top = 0) {
        if (output[0]) throw new RangeError(new TextDecoder().decode(output.subarray(1)));
        const planes = [], view = new DataView(output.buffer, output.byteOffset);
        let cursor = 1;
        while (cursor < output.length) {
            const x = view.getInt32(cursor, true), y = view.getInt32(cursor + 4, true);
            const w = view.getUint32(cursor + 8, true), h = view.getUint32(cursor + 12, true);
            const kind = view.getUint32(cursor + 16, true);
            cursor += 20;
            planes.push({x: left + x, y: top + y, width: w, height: h, kind, pixels: output.subarray(cursor, cursor + w * h)});
            cursor += w * h;
        }
        return planes;
    }

    function responseText(output) {
        const text = new TextDecoder().decode(output.subarray(1));
        if (output[0]) throw new Error(text.trim());
        return text;
    }

    function encodeStrings(strings) {
        const encoder = new TextEncoder();
        const parts = strings.map(s => encoder.encode(s));
        const input = new Uint8Array(parts.reduce((sum, p) => sum + p.length + 4, 0));
        const view = new DataView(input.buffer);
        let offset = 0;
        for (const part of parts) {
            view.setUint32(offset, part.length, true);
            input.set(part, offset + 4);
            offset += part.length + 4;
        }
        return input;
    }

    // Contours consist of a start point and line endpoints or cubic controls
    // and endpoints, in local script pixels. The format preserves open paths.
    function pathBytes(contours) {
        const size = contours.reduce((n, c) =>
            n + 24 + c.segments.reduce((sum, values) => sum + 1 + 8 * values.length, 0), 0);
        const input = new Uint8Array(size);
        const view = new DataView(input.buffer);
        let cursor = 0;
        function coords(numbers) {
            for (const v of numbers) {
                if (!Number.isFinite(v)) throw new RangeError("nonfinite path coordinate");
                view.setFloat64(cursor, v, true);
                cursor += 8;
            }
        }
        for (const {start, segments, closed = true} of contours) {
            if (!segments.length) throw new RangeError("empty path contour");
            if (start.length !== 2) throw new RangeError("invalid path start");
            view.setUint32(cursor, Number(closed), true);
            view.setUint32(cursor + 4, segments.length, true);
            cursor += 8;
            coords(start);
            for (const segment of segments) {
                if (segment.length !== 2 && segment.length !== 6) throw new RangeError("invalid path segment");
                input[cursor++] = segment.length / 2;
                coords(segment);
            }
        }
        return input;
    }

    function responseBytes(bytes) {
        if (bytes[0]) throw new RangeError(new TextDecoder().decode(bytes.subarray(1)));
        return bytes.slice(1);
    }

    function readPath(bytes) {
        const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
        const contours = [];
        let pos = 0;
        const coordinate = () => { const value = view.getFloat64(pos, true); pos += 8; return value; };
        while (pos < bytes.length) {
            const closed = Boolean(view.getUint32(pos, true));
            const count = view.getUint32(pos + 4, true);
            pos += 8;
            const start = [coordinate(), coordinate()];
            const segments = [];
            for (let i = 0; i < count; i++) segments.push(Array.from({length: 2 * bytes[pos++]}, coordinate));
            contours.push({start, segments, closed});
        }
        return contours;
    }

    function pointBytes(points) {
        if (!points.length || points.some(p => p.length !== 2 || ![...p].every(Number.isFinite))) {
            throw new RangeError("expected a nonempty sequence of finite points");
        }
        return new Uint8Array(Float64Array.from(points.flatMap(p => [...p])).buffer);
    }

    function pointLimit(n) {
        if (!Number.isInteger(n) || n < 2 || n > 0xffffffff) throw new RangeError("invalid point budget");
        return n;
    }

    function editPath(first, second, op, arg, count, limit) {
        return withBytes(second.length, ptr => {
            new Uint8Array(core.memory.buffer, ptr, second.length).set(second);
            return responseBytes(compileBytes(pathBytes(first), (src, n, out) =>
                core.kara_path_edit(src, n, ptr, second.length, out, op, arg, count, limit)));
        });
    }

    function polyline(input, op, a = 0, b = 0, count = 0) {
        return responseBytes(compileBytes(input, (ptr, n, out) => core.kara_polyline(ptr, n, out, op, a, b, count)));
    }

    function pointsOf(bytes) {
        const xy = new Float64Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 8);
        return Array.from({length: xy.length / 2}, (_, i) => [xy[2*i], xy[2*i+1]]);
    }

    function vectorPath(contours, op, arg, limit) {
        const input = pathBytes(contours);
        if (!Number.isInteger(limit) || limit < 2 || limit > 0xffffffff) throw new RangeError("invalid point budget");
        const response = compileBytes(input, (ptr, len, out) => core.kara_path(ptr, len, out, op, arg, limit));
        if (response[0]) throw new RangeError(new TextDecoder().decode(response.subarray(1)));
        return new Float64Array(response.slice(1).buffer);
    }

    const channels = ["blur", "border", "face_opacity", "fill", "opacity", "outline",
        "position", "rotation", "scale", "shadow", "skew"];
    function channelMask(declared) {
        let mask = 0;
        for (const name of declared) {
            const bit = channels.indexOf(name);
            if (bit < 0) throw new RangeError("unknown animation channel");
            mask |= 1 << bit;
        }
        return mask;
    }

    function clipRecords(clips) {
        const bytes = new Uint8Array(clips.length * 24);
        const view = new DataView(bytes.buffer);
        clips.forEach(({start, duration, hold = true, compose = false, channels: declared}, i) => {
            if (!Number.isFinite(start) || !Number.isFinite(duration) || duration <= 0) {
                throw new RangeError("invalid animation clock");
            }
            const mask = channelMask(declared);
            view.setFloat64(i * 24, start, true);
            view.setFloat64(i * 24 + 8, duration, true);
            view.setUint32(i * 24 + 16, Number(Boolean(hold)) | (Number(Boolean(compose)) << 1), true);
            view.setUint32(i * 24 + 20, mask, true);
        });
        return bytes;
    }

    function fitLyricRow(rules, nodes, {enterScale = 1, exitScale = 1, displayEnd = 0,
        releaseEnd = 0, timingEnd = 0, adaptive = false} = {}) {
        const size = rules.reduce((n, rule) => n + 32 + 4 * rule.targets.length, 48 + 24 * nodes.length);
        const input = new Uint8Array(size), data = new DataView(input.buffer);
        let cursor = 0;
        function time(value) { data.setFloat64(cursor, value, true); cursor += 8; }
        function integer(value) { data.setUint32(cursor, value, true); cursor += 4; }
        for (const value of [enterScale, exitScale, displayEnd, releaseEnd, timingEnd]) time(value);
        integer(Number(adaptive));
        integer(nodes.length);
        for (const {start, end, origin = start} of nodes) { time(start); time(end); time(origin); }
        for (const {at, duration, offset = 0, cue = false, fitEnd, hold = true, targets} of rules) {
            if (typeof at !== "number" && at !== "enter" && at !== "exit") throw new RangeError("invalid lyric rule anchor");
            if (fitEnd != null && !["before_exit", "display"].includes(fitEnd)) throw new RangeError("invalid lyric fitting mode");
            integer(Number(at === "enter") | Number(at === "exit") << 1 | Number(cue) << 2
                | Number(fitEnd === "before_exit") << 3 | Number(fitEnd === "display") << 4 | Number(hold) << 5);
            time(typeof at === "number" ? at : 0);
            time(duration);
            time(offset);
            integer(targets.length);
            for (const i of targets) {
                if (!Number.isSafeInteger(i) || i < 0 || i >= nodes.length) throw new RangeError("invalid lyric target index");
                integer(i);
            }
        }
        const output = new DataView(compileBytes(input, core.kara_fit_lyric_row).buffer);
        cursor = 0;
        const word = () => { const v = output.getUint32(cursor, true); cursor += 4; return v; };
        const seconds = () => { const v = output.getFloat64(cursor, true); cursor += 8; return v; };
        const clips = [];
        const fitted = rules.map((_, rule) => {
            const status = word();
            if (!status) return null;
            const hold = status === 2, prefix = seconds(), count = word();
            for (let clock = 0; clock < count; clock++) {
                clips.push({rule, clock, start:seconds(), duration:seconds(), hold, prefix});
            }
            return {hold, prefix};
        });
        const sequences = Array.from({length:word()}, () => Object.freeze(Array.from({length:word()}, () => clips[word()])));
        return {rules:fitted, clips, timelines:nodes.map(() => sequences[word()])};
    }

    function checkClipChannels(bytes) {
        const conflicts = withBytes(bytes.length, ptr => {
            new Uint8Array(core.memory.buffer, ptr, bytes.length).set(bytes);
            return core.kara_clip_conflict(ptr, bytes.length / 24);
        });
        if (conflicts) throw new RangeError("overlapping animation channels: " +
            channels.filter((_, i) => conflicts & (1 << i)).join(", "));
    }

    // Scalar component ranges in the native VisualState record, ordered by channels.
    const offsets = [0, 1, 2, 3, 6, 7, 10, 12, 13, 15, 17, 19];
    const defaultState = [0, 0, 1, 255, 255, 255, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0];
    function writeChannel(values, key, value, base) {
        const bit = channels.indexOf(key);
        if (bit < 0) throw new RangeError("unknown state channel " + key);
        const width = offsets[bit + 1] - offsets[bit];
        const parts = width === 1 ? [value] : value;
        if (!Array.isArray(parts) || parts.length !== width ||
            !Array.from(parts).every(Number.isFinite)) throw new RangeError("invalid channel " + key);
        if ((width === 3 && !parts.every(v => Number.isInteger(v) && v >= 0 && v <= 255)) ||
            (base && (key === "opacity" || key === "face_opacity") && (value < 0 || value > 1)) ||
            (base && (key === "blur" || key === "border") && value < 0)) {
            throw new RangeError("invalid channel " + key);
        }
        values.set(parts, offsets[bit]);
    }

    function encodeBase(base) {
        const values = Float64Array.from(defaultState);
        for (const key of channels) if (Object.hasOwn(base, key)) writeChannel(values, key, base[key], true);
        return values;
    }

    function readState(base, mask, output) {
        const state = {...base};
        const sampled = new Float64Array(core.memory.buffer, output, 19);
        channels.forEach((key, i) => {
            if (mask & (1 << i)) {
                const fields = sampled.subarray(offsets[i], offsets[i + 1]);
                state[key] = fields.length === 1 ? fields[0] : Array.from(fields);
            }
        });
        return state;
    }

    function prepareTimeline(clips) {
        const count = clips.length;
        const operations = new Uint8Array(count * 160);
        const header = new DataView(operations.buffer);
        const clocks = clipRecords(clips.map((clip, i) => {
            const {type = "tween", rate = type === "slide" ? "smooth" : "linear"} = clip;
            const rateId = ["linear", "smooth", "smoother"].indexOf(rate);
            if (rateId < 0) throw new RangeError("unknown timeline rate");
            const values = new Float64Array(operations.buffer, i * 160 + 8, 19);
            let kind, declared;
            if (type === "tween") {
                declared = Object.keys(clip.target);
                for (const key of declared) writeChannel(values, key, clip.target[key], false);
                kind = 0;
            } else if (type === "fadeIn" || type === "fadeOut") {
                kind = type === "fadeIn" ? 1 : 2;
                declared = ["opacity"];
            } else if (type === "jump") {
                const height = clip.height ?? 12;
                if (!Number.isFinite(height) || rate !== "linear") throw new RangeError("invalid jump");
                kind = 3;
                values[0] = height;
                declared = ["position"];
            } else if (type === "slide") {
                const {offset, entering, fastReveal = true} = clip;
                if (!Array.isArray(offset) || offset.length !== 2 || !Array.from(offset).every(Number.isFinite)
                    || typeof entering !== "boolean" || typeof fastReveal !== "boolean") {
                    throw new RangeError("invalid slide");
                }
                kind = entering ? (fastReveal ? 6 : 5) : 4;
                values.set(offset);
                declared = ["position", "opacity"];
            } else {
                throw new RangeError("unknown timeline effect " + type);
            }
            header.setUint32(i * 160, kind, true);
            header.setUint32(i * 160 + 4, rateId, true);
            return {...clip, channels: declared};
        }));
        checkClipChannels(clocks);
        const records = new Uint8Array(clocks.length + operations.length);
        records.set(clocks);
        records.set(operations, clocks.length);
        // Copy once per seek into Wasm. The closure can be retained without
        // holding a native allocation or invalidating a view on memory growth.
        return (base, time) => {
            if (!Number.isFinite(time)) throw new RangeError("invalid seek time");
            const values = encodeBase(base);
            return withBytes(records.length + values.byteLength * 2, ptr => {
                new Uint8Array(core.memory.buffer, ptr, records.length).set(records);
                const input = ptr + records.length, output = input + values.byteLength;
                new Float64Array(core.memory.buffer, input, 19).set(values);
                const mask = core.kara_sample_timeline(ptr, ptr + clocks.length, count, input, time, output);
                if (mask < 0) throw new RangeError("invalid sampled visual state");
                if (!mask) return base;
                return readState(base, mask, output);
            });
        };
    }

    function rectangleBytes(keys) {
        if (keys instanceof Uint8Array) {
            if (keys.length % 40) throw new RangeError("invalid packed rectangle key length");
            return keys;
        }
        if (!Array.isArray(keys) || keys.some(k => k.length !== 2 || k[1].length !== 4)) {
            throw new RangeError("invalid rectangle keys");
        }
        const values = Float64Array.from(keys.flatMap(([time, bounds]) => [time, ...bounds]));
        return new Uint8Array(values.buffer);
    }

    function releaseRectangles(tracks) {
        if (!tracks.length) return [];
        const records = tracks.map(({keys, origin = 0, times}) => ({bytes: rectangleBytes(keys), origin, times}));
        const input = new Uint8Array(records.reduce((size, t) => size + (3 + t.times.length)*8 + t.bytes.length, 0));
        const fields = new Float64Array(input.buffer);
        let offset = 0;
        for (const {bytes, origin, times} of records) {
            fields.set([bytes.length/40, times.length, origin], offset);
            fields.set(times, offset + 3);
            offset += 3 + times.length;
            input.set(bytes, offset * 8);
            offset += bytes.length / 8;
        }
        const result = compileBytes(input, (ptr, n, out) => core.kara_release_rectangles(ptr, n/8, out));
        return rectangleTracks(result);
    }

    function validateRectangleBytes(bytes) {
        return withBytes(bytes.length, ptr => {
            new Uint8Array(core.memory.buffer, ptr, bytes.length).set(bytes);
            return core.kara_validate_rectangles(ptr, bytes.length / 40);
        });
    }

    function editRectangle(keys, edit) {
        const source = rectangleBytes(keys);
        let op, args;
        if (edit.type === "rows") {
            op = 0;
            args = [edit.top, edit.bottom];
        } else if (edit.type === "release" || edit.type === "trimEnd") {
            op = edit.type === "release" ? 1 : 2;
            args = [edit.time];
        } else if (edit.type === "outside") {
            op = edit.left ? 3 : 4;
            args = [edit.offset];
            for (const path of edit.paths) {
                args.push(path.length);
                for (const key of path) {
                    if (key.length !== 3) throw new RangeError("invalid scanline path");
                    args.push(...key);
                }
            }
        } else throw new RangeError("unknown rectangle edit");
        const data = new Uint8Array(source.length + 8 * args.length);
        data.set(source);
        new Float64Array(data.buffer, source.length).set(args);
        return compileBytes(data, (ptr, n, out) => core.kara_edit_rectangles(ptr, n/8, source.length/40, op, out));
    }

    function rectangleTracks(result) {
        const lengths = new DataView(result.buffer, result.byteOffset, result.byteLength);
        const clips = [];
        for (let i = 0; i < result.length;) {
            const end = i + 8 + 40 * lengths.getFloat64(i, true);
            clips.push(result.subarray(i+8, end));
            i = end;
        }
        return clips;
    }

    function hookBytes(result) {
        if (result[0] === 2) {
            const error = new RangeError("Hook GPU work budget exceeded");
            Object.assign(error, decodeIndex(result.slice(1)).error);
            throw error;
        }
        if (result[0]) throw new RangeError(new TextDecoder().decode(result.subarray(1)));
        return result.subarray(1);
    }
    function compileWithFonts(input, fonts, compile) {
        const handles = Array.from(fonts).map(face => {
            const id = fontHandles.get(face);
            if (!id) throw new TypeError("expected an open font from this engine");
            return id;
        });
        return withBytes(handles.length * 4, ptr => {
            new Uint32Array(core.memory.buffer, ptr, handles.length).set(handles);
            return compileBytes(input, (src, n, out) => compile(src, n, out, ptr, handles.length));
        });
    }

    function exportScene(scene, fonts, masks, byteCount, mode = "hook", buffers = []) {
        const packedSize = buffers.reduce((size, data) => size + data.byteLength, 0);
        const input = new Uint8Array(4 + scene.length + packedSize + byteCount);
        new DataView(input.buffer).setUint32(0, scene.length, true);
        input.set(scene, 4);
        let start = 4 + scene.length;
        for (const data of buffers) {
            input.set(data, start);
            start += data.byteLength;
        }
        for (const [pixels, offset] of masks) input.set(pixels, start + offset);
        return finishScene(input, fonts, mode);
    }

    function finishScene(input, fonts, mode) {
        if (mode === "pack") return input;
        if (mode === "prepare") return preparePayload(input, fonts);
        const result = compileWithFonts(input, fonts, mode === "resources" ? core.kara_scene_resources : core.kara_export_draws);
        return hookBytes(result);
    }

    const vectorShapeCatalogs = new FinalizationRegistry(handle => core.kara_vector_shapes_free(handle));
    function createVectorShapes() {
        let handle = core.kara_vector_shapes_new();
        function current() {
            if (!handle) throw new TypeError("vector shape catalog is closed");
            return handle;
        }
        const catalog = {
            add(shape) {
                const input = new TextEncoder().encode(JSON.stringify(shape, sceneValue));
                return JSON.parse(responseText(compileBytes(input, (ptr, len, out) =>
                    core.kara_vector_shape_add_named(current(), ptr, len, out))));
            },
            packed() {
                return withBytes(4, out => takeBytes(core.kara_vector_shapes_snapshot(current(), false, out), out));
            },
            named() {
                return withBytes(4, out => JSON.parse(new TextDecoder().decode(
                    takeBytes(core.kara_vector_shapes_snapshot(current(), true, out), out))));
            },
            close() {
                if (!handle) return;
                vectorShapeCatalogs.unregister(catalog);
                core.kara_vector_shapes_free(handle);
                handle = 0;
            },
        };
        vectorShapeCatalogs.register(catalog, handle, catalog);
        return catalog;
    }

    const sceneBranches = new WeakMap();
    const branchResources = new FinalizationRegistry(handle => core.kara_scene_branch_free(handle));
    function sceneName(name) {
        // TextEncoder replaces isolated UTF-16 surrogates. Preserve their
        // individual code points just as the native Python binding does.
        if (!/[\ud800-\udfff]/u.test(name)) return new TextEncoder().encode(name);
        const bytes = [];
        for (const ch of name) {
            const code = ch.codePointAt(0);
            if (code >= 0xd800 && code <= 0xdfff) {
                bytes.push(0xe0 | code >> 12, 0x80 | code >> 6 & 63, 0x80 | code & 63);
            } else {
                bytes.push(...new TextEncoder().encode(ch));
            }
        }
        return Uint8Array.from(bytes);
    }

    function branchNames(names) {
        const parts = names.map(sceneName);
        const bytes = new Uint8Array(parts.reduce((n, p) => n + p.length, Math.max(0, parts.length - 1)));
        let pos = 0;
        for (const [i, part] of parts.entries()) {
            if (i) bytes[pos++] = 0xff;
            bytes.set(part, pos);
            pos += part.length;
        }
        return bytes;
    }

    function prepareSceneBranch(nodes) {
        const ids = new Map();
        const data = new Uint8Array(32 * nodes.length);
        const view = new DataView(data.buffer);
        let wide = false;
        const slots = nodes.map(({id, parent, dependencies, kind = "draw", extruded = false, layer = 0, lifetime}, i) => {
            if (ids.has(id)) throw new RangeError("duplicate object identity or group cycle");
            const parentIndex = parent == null ? -1 : ids.get(parent);
            if (parentIndex === undefined) throw new RangeError("branch parent must precede its child");
            const tag = {dialogue: 0, group: 1, draw: extruded ? 3 : 2}[kind];
            if (!Number.isInteger(tag)) throw new RangeError("unknown scene node kind");
            if (typeof layer !== "bigint" && !Number.isSafeInteger(layer)) throw new RangeError("invalid integer layer");
            const level = BigInt(layer);
            const fits = BigInt.asIntN(64, level) === level;
            wide ||= !fits;
            ids.set(id, i);
            const offset = i * 32;
            view.setInt32(offset, parentIndex, true);
            view.setUint32(offset + 4, tag, true);
            view.setBigInt64(offset + 8, fits ? level : 0n, true);
            view.setFloat64(offset + 16, lifetime[0], true);
            view.setFloat64(offset + 24, lifetime[1], true);
            return {id, parent: parentIndex, tag, layer: level, refs: dependencies == null ? null : Array.from(dependencies)};
        });
        const names = slots.every(s => typeof s.id === "string") ? branchNames(slots.map(s => s.id)) : null;
        let windows;
        const handle = withBytes(data.length + 16 * slots.length + (names?.length ?? 0), ptr => {
            new Uint8Array(core.memory.buffer, ptr, data.length).set(data);
            const out = ptr + data.length;
            const branchPtr = core.kara_scene_branch(ptr, data.length, out);
            if (!branchPtr) throw new RangeError("invalid scene hierarchy");
            if (names) {
                const np = out + 16 * slots.length;
                new Uint8Array(core.memory.buffer, np, names.length).set(names);
                if (!core.kara_scene_branch_names(branchPtr, np, names.length)) {
                    core.kara_scene_branch_free(branchPtr);
                    throw new RangeError("scene branch names do not match its slots");
                }
            }
            windows = new Float64Array(core.memory.buffer, out, 2 * slots.length).slice();
            return branchPtr;
        });
        const faces = withBytes(4, out => new Uint32Array(takeBytes(core.kara_scene_branch_faces(handle, out), out).buffer));
        const branch = {close() {
            if (sceneBranches.delete(branch)) {
                branchResources.unregister(branch);
                core.kara_scene_branch_free(handle);
            }
        }};
        sceneBranches.set(branch, {handle, slots, windows, faces, wide, named: names !== null});
        branchResources.register(branch, handle, branch);
        return branch;
    }

    function resolveBranchEdges(sources, slots) {
        function resolve(find) {
            const edges = [];
            slots.forEach(({refs}, i) => {
                if (refs === null) return;
                edges.push(i, refs.length);
                for (const target of refs) {
                    const index = find(target);
                    if (index < 0) throw new RangeError(`missing visual dependency ${String(target)}`);
                    edges.push(index);
                }
            });
            return edges;
        }
        // Map preserves the existing JS identity semantics for non-string IDs.
        if (sources.some(s => !s.named)) {
            const ids = new Map();
            slots.forEach(({id, tag}, i) => {
                if (ids.has(id)) throw new RangeError("duplicate object identity or group cycle");
                ids.set(id, tag ? i : -1);
            });
            return resolve(id => ids.get(id) ?? -1);
        }
        const handles = Uint32Array.from(sources, s => s.handle);
        return withBytes(handles.byteLength + 4, ptr => {
            new Uint32Array(core.memory.buffer, ptr, handles.length).set(handles);
            const bad = ptr + handles.byteLength;
            const dir = core.kara_scene_directory(ptr, handles.length, bad);
            if (!dir) {
                const index = new DataView(core.memory.buffer).getInt32(bad, true);
                throw new RangeError(index < 0 ? "invalid scene branch directory" : "duplicate object identity or group cycle");
            }
            try {
                return resolve(id => {
                    if (typeof id !== "string") return -1;
                    const bytes = sceneName(id);
                    return withBytes(bytes.length, p => {
                        new Uint8Array(core.memory.buffer, p, bytes.length).set(bytes);
                        return core.kara_scene_directory_find(dir, p, bytes.length);
                    });
                });
            } finally {
                core.kara_scene_directory_free(dir);
            }
        });
    }

    function joinSceneBranches(branches) {
        const sources = Array.from(branches).map(b => {
            const source = sceneBranches.get(b);
            if (!source) throw new TypeError("scene branch is closed or belongs to another engine");
            return source;
        });
        const slots = [];
        const bases = [];
        const layers = [];
        const wide = sources.some(s => s.wide);
        const windows = new Float64Array(2 * sources.reduce((count, source) => count + source.slots.length, 0));
        for (const source of sources) {
            const levels = [];
            const base = slots.length;
            bases.push(base);
            windows.set(source.windows, 2 * base);
            for (const s of source.slots) {
                slots.push(s);
                if (wide) levels.push(s.layer + (s.parent < 0 ? 0n : levels[s.parent]));
            }
            if (wide) for (const local of source.faces) layers.push(levels[local]);
        }
        const edges = resolveBranchEdges(sources, slots);
        const ranks = wide ? new Map([...new Set(layers)].sort((a, b) => a < b ? -1 : a > b ? 1 : 0)
            .map((z, i) => [z, BigInt(i)])) : null;
        const handles = Uint32Array.from(sources, s => s.handle);
        const rankOffset = Math.ceil(handles.byteLength / 8) * 8;
        const edgeOffset = rankOffset + layers.length * 8;
        const orderOffset = edgeOffset + edges.length * 4;
        const depOffset = orderOffset + 4 * slots.length;
        return withBytes(depOffset + slots.length, ptr => {
            new Uint32Array(core.memory.buffer, ptr, handles.length).set(handles);
            if (wide) new BigInt64Array(core.memory.buffer, ptr + rankOffset, layers.length).set(layers.map(z => ranks.get(z)));
            new Uint32Array(core.memory.buffer, ptr + edgeOffset, edges.length).set(edges);
            const status = core.kara_scene_branch_refs(ptr, handles.length, ptr + edgeOffset, edges.length,
                ptr + orderOffset, ptr + depOffset, slots.length);
            if (status < 0) throw new RangeError("invalid scene dependencies");
            const order = new Uint32Array(core.memory.buffer, ptr + orderOffset, slots.length).slice();
            if (status) throw new RangeError("dependency cycle: " + Array.from(order.slice(0, status), i => slots[i].id).join(", "));
            const referenced = new Uint8Array(core.memory.buffer, ptr + depOffset, slots.length).slice();
            const data = withBytes(4, out => takeBytes(
                core.kara_scene_branch_paints(ptr, handles.length, ptr + rankOffset, layers.length, out), out));
            const records = new Uint32Array(data.buffer), paints = [];
            for (let i = 0; i < records.length; i += 2) {
                const code = records[i], owner = records[i + 1];
                paints.push({index: bases[owner] + sources[owner].faces[code >>> 1], side: Boolean(code & 1)});
            }
            return {order, windows, referenced, paints};
        });
    }

    const targetCatalogs = new FinalizationRegistry(handle => core.kara_free_targets(handle));
    function prepareLyricTargets(line, branches = []) {
        const bytes = new TextEncoder().encode(JSON.stringify(line));
        // Materialize user iterators/getters before reading any live handles.
        const handles = Array.from(branches).map(branch => {
            const source = sceneBranches.get(branch);
            if (!source) throw new TypeError("scene branch is closed or belongs to another engine");
            if (!source.named) throw new TypeError("lyric target ancestry requires named scene branches");
            return source.handle;
        });
        let handle = withBytes(4 + handles.length * 4, slot => {
            new Uint32Array(core.memory.buffer, slot + 4, handles.length).set(handles);
            responseText(compileBytes(bytes, (ptr, n, out) => core.kara_prepare_branch_targets(
                ptr, n, out, slot, slot + 4, handles.length)));
            return new DataView(core.memory.buffer).getUint32(slot, true);
        });
        const catalog = {
            query(options = {}) {
                const request = new TextEncoder().encode(JSON.stringify(options));
                if (!handle) throw new TypeError("lyric target catalog is closed");
                return JSON.parse(responseText(compileBytes(request, (ptr, n, out) =>
                    core.kara_query_targets(ptr, n, out, handle))));
            },
            close() {
                if (!handle) return;
                targetCatalogs.unregister(catalog);
                core.kara_free_targets(handle);
                handle = 0;
            },
        };
        targetCatalogs.register(catalog, handle, catalog);
        return catalog;
    }

    const preparedScenes = new FinalizationRegistry(handle => core.kara_free_scene(handle));
    function preparePayload(input, fonts) {
        let handle = withBytes(4, slot => {
            hookBytes(compileWithFonts(input, fonts, (ptr, len, out, faces, count) =>
                core.kara_prepare_draws(ptr, len, out, faces, count, slot)));
            return new DataView(core.memory.buffer).getUint32(slot, true);
        });
        function render(options, resources) {
            if (!handle) throw new TypeError("prepared scene is closed");
            const bytes = new TextEncoder().encode(JSON.stringify(options, sceneValue));
            // Reading host options can invoke getters that close this snapshot.
            if (!handle) throw new TypeError("prepared scene is closed");
            return hookBytes(compileBytes(bytes, (ptr, len, out) =>
                core.kara_compile_prepared(ptr, len, out, handle, Number(resources))));
        }
        const scene = {
            exportHook(options = {}) { return render(options, false); },
            resources(options = {}) { return unpackResources(render(options, true)); },
            close() {
                if (!handle) return;
                preparedScenes.unregister(scene);
                core.kara_free_scene(handle);
                handle = 0;
            },
        };
        preparedScenes.register(scene, handle, scene);
        return scene;
    }

    function compileDraws({width, height, start = 0, end, draws, shapeDrawData, paintKeys, paintKeyData, motionLayerData, vectorShapeData, fonts = [], paths = {}, materials = {}, motions = {}, motionLayers = [], definitions = {}, overlay = false, reconcileTracks = false, sourceFps = 0, maxBytes = Infinity}, mode = "hook") {
        if (!Array.isArray(draws) || !(maxBytes >= 0)) throw new RangeError("invalid draws or byte budget");
        const masks = new Map();
        let byteCount = 0;
        const packDraw = ({planes, ...draw}) => {
            if (draw.group) draw.group = {...draw.group, draws:draw.group.draws.map(packDraw)};
            if (planes === undefined) return draw;
            const packed = planes.map(({pixels, ...plane}) => {
                if (pixels === undefined && plane.solid === true) return plane;
                if (!(pixels instanceof Uint8Array)) throw new TypeError("expected mask bytes");
                if (!masks.has(pixels)) { masks.set(pixels, byteCount); byteCount += pixels.byteLength; }
                return {...plane, offset: masks.get(pixels), length: pixels.byteLength};
            });
            return {...draw, planes: packed};
        };
        const descriptors = draws.map(packDraw);
        const namedPaths = Object.entries(paths);
        const binary = namedPaths.filter(([, value]) => value instanceof Uint8Array);
        if (binary.length) paths = Object.fromEntries(namedPaths.filter(([, value]) => !(value instanceof Uint8Array)));
        const packedPaths = binary.map(([name, data]) => [name, data.byteLength]);
        const buffers = binary.map(([, data]) => data);
        const packedClipKeys = [];
        if (definitions.clips?.some(clip => Object.hasOwn(clip, "keyData"))) {
            definitions = {...definitions, clips: definitions.clips.map((clip, i) => {
                if (!Object.hasOwn(clip, "keyData")) return clip;
                const {keyData, ...fields} = clip;
                if (!(keyData instanceof Uint8Array) || "keys" in fields || "highlight" in fields) {
                    throw new TypeError("keyData requires packed rectangle bytes and a single key source");
                }
                packedClipKeys.push([i, keyData.byteLength]);
                buffers.push(keyData);
                return fields;
            })};
        }
        if (shapeDrawData !== undefined) {
            if (!(shapeDrawData instanceof Uint8Array)) throw new TypeError("shapeDrawData requires packed drawing bytes");
            buffers.push(shapeDrawData);
        }
        if (paintKeyData !== undefined) {
            if (!(paintKeyData instanceof Uint8Array) || paintKeys !== undefined) throw new TypeError("paintKeyData requires packed bytes and a single paint key table");
            buffers.push(paintKeyData);
        }
        if (motionLayerData !== undefined) {
            if (!(motionLayerData instanceof Uint8Array)) throw new TypeError("motionLayerData requires packed motion layer bytes");
            buffers.push(motionLayerData);
        }
        if (vectorShapeData !== undefined) {
            if (!(vectorShapeData instanceof Uint8Array)) throw new TypeError("vectorShapeData requires packed vector shape bytes");
            buffers.push(vectorShapeData);
        }
        const scene = new TextEncoder().encode(JSON.stringify({width, height, start, end, paths, packedPaths, packedClipKeys, packedShapeDrawBytes: shapeDrawData?.byteLength, paintKeys, packedPaintKeyBytes: paintKeyData?.byteLength, packedMotionLayerBytes: motionLayerData?.byteLength, packedVectorShapeBytes: vectorShapeData?.byteLength, materials, motions, motionLayers, definitions, overlay, reconcileTracks, sourceFps,
            maxBytes: maxBytes < 2 ** 32 ? Math.floor(maxBytes) : undefined, draws: descriptors},
            sceneValue));
        return exportScene(scene, fonts, masks, byteCount, mode, buffers);
    }

    function transferableScene(scene) {
        if (!(scene instanceof Uint8Array)) return compileDraws(scene, "pack");
        if (scene[0] === 75 && scene[1] === 70 && scene[2] === 82 && scene[3] === 49) return scene;
        return exportScene(scene, [], [], 0, "pack");
    }

    function planSceneFragments(passes, {workers, minimumPasses = 1} = {}) {
        const uint = value => Number.isInteger(value) && value >= 0 && value <= 0xffffffff;
        if (!uint(workers) || !workers || !uint(minimumPasses) || !minimumPasses) {
            throw new RangeError("fragment worker and pass counts must be positive integers");
        }
        const rows = new Map(), bands = new Map();
        function identity(table, key) {
            if (!table.has(key)) table.set(key, table.size + 1);
            return table.get(key);
        }
        const labels = [];
        for (const [row, band] of passes) {
            if ((row != null && typeof row !== "string" && !Number.isSafeInteger(row))
                || (band != null && typeof band !== "string")) {
                throw new TypeError("fragment passes require a row identity and optional band name");
            }
            labels.push(row == null ? 0 : identity(rows, row), band ? identity(bands, band) : 0);
        }
        const n = labels.length / 2, capacity = Math.min(n, workers) + 1;
        const {groups, stops} = withBytes(4 * (4*n + capacity), ptr => {
            const words = new Uint32Array(core.memory.buffer, ptr, 4*n + capacity);
            words.set(labels);
            const count = core.kara_fragment_schedule(ptr, n, workers, minimumPasses, 0, 0, 0, 0,
                ptr + 8*n, ptr + 12*n, ptr + 16*n);
            if (!count) throw new RangeError("invalid fragment schedule");
            const data = new Uint32Array(core.memory.buffer, ptr);
            const groups = [];
            let start = 0;
            for (let i = 0; i < count; i++) {
                const end = data[4*n + i];
                groups.push(data.slice(3*n + start, 3*n + end));
                start = end;
            }
            return {groups, stops: data.slice(2*n, 3*n)};
        });
        return {
            groups, get bandEnds() { return stops.slice(); },
            positions(order, emitted, {joins = []} = {}) {
                const inputs = [Array.from(order), Array.from(emitted), Array.from(joins)];
                if (inputs.some(table => table.some(i => !uint(i))) || inputs[0].at(-1) >= n) {
                    throw new RangeError("invalid fragment painter positions");
                }
                const [global, selected, adjacent] = inputs;
                const a = global.length, b = a + selected.length, c = b + adjacent.length, d = c + n;
                return withBytes(4 * (d + selected.length), ptr => {
                    const data = new Uint32Array(core.memory.buffer, ptr, d + selected.length);
                    data.set(global); data.set(selected, a); data.set(adjacent, b); data.set(stops, c);
                    const status = core.kara_fragment_positions(ptr, a, ptr+4*a, selected.length,
                        ptr+4*b, adjacent.length, ptr+4*c, n, ptr+4*d);
                    if (status < 0) throw new RangeError("invalid fragment painter positions");
                    return status ? new Uint32Array(core.memory.buffer, ptr+4*d, selected.length).slice() : null;
                });
            },
        };
    }

    function composeSceneFragments(scenes, order) {
        const parts = Array.from(scenes, transferableScene);
        if (!parts.length) throw new RangeError("at least one scene fragment is required");
        let mode = 0xffffffff;
        const tables = [];
        if (order != null && typeof order === "object" && "positions" in order) {
            const positions = Array.from(order.positions);
            if (positions.length !== parts.length) throw new RangeError("supply one position table per fragment");
            mode = 0xfffffffe;
            for (const table of positions) {
                const ranks = Array.from(table);
                if (ranks.some(i => !Number.isInteger(i) || i < 0 || i > 0xffffffff)) throw new RangeError("invalid fragment painter position");
                tables.push([ranks.length], ranks);
            }
        } else if (order != null) {
            const indices = Array.from(order);
            if (indices.length >= 0xfffffffe || indices.some(i => !Number.isInteger(i) || i < 0 || i >= parts.length)) throw new RangeError("invalid fragment draw order");
            mode = indices.length;
            tables.push(indices);
        }
        const bytes = new Uint8Array(12 + parts.reduce((n, p) => n + 4 + p.length, 0) + tables.reduce((n, t) => n + 4 * t.length, 0));
        const view = new DataView(bytes.buffer);
        bytes.set([75, 70, 82, 49]);
        view.setUint32(4, parts.length, true);
        view.setUint32(8, mode, true);
        let cursor = 12;
        for (const part of parts) {
            view.setUint32(cursor, part.length, true);
            bytes.set(part, cursor + 4);
            cursor += 4 + part.length;
        }
        for (const table of tables) for (const index of table) {
            view.setUint32(cursor, index, true);
            cursor += 4;
        }
        return bytes;
    }

    function unpackResources(packed) {
        const sizes = new DataView(packed.buffer, packed.byteOffset, 12);
        const shaderAt = 12 + sizes.getUint32(0, true);
        const maskAt = shaderAt + sizes.getUint32(4, true);
        const dataAt = maskAt + sizes.getUint32(8, true);
        const decoder = new TextDecoder();
        return {
            metadata: JSON.parse(decoder.decode(packed.subarray(12, shaderAt))),
            shader: decoder.decode(packed.subarray(shaderAt, maskAt)),
            mask: packed.slice(maskAt, dataAt),
            data: packed.slice(dataAt),
        };
    }

    function decodeIndex(output) {
        const view = new DataView(output.buffer);
        const root = view.getInt32(0, true);
        if (root === -2) throw new RangeError(new TextDecoder().decode(output.subarray(4)));
        if (root === -1) {
            return {root, error: {
                time: view.getFloat64(4, true),
                tile: view.getInt32(12, true),
                owner: view.getInt32(16, true),
                count: view.getBigInt64(20, true),
                limit: view.getBigInt64(28, true),
            }};
        }
        return {root, records: output.subarray(4)};
    }

    function releaseFont({handle, data, words}) {
        core.kara_font_free(handle);
        core.kara_free(data, words);
    }
    const fontResources = new FinalizationRegistry(releaseFont);
    const fontHandles = new WeakMap();

    function textBox(values) {
        if (values.length !== 4 || values.some(v => !Number.isFinite(v))) throw new RangeError("invalid text box");
        return values;
    }
    function measuredTextCells(cells) {
        const glyphs = Float64Array.from(cells.flatMap(({start, end, bounds, ink, gap = 0, border = 0}) =>
            [start, end, ...textBox(bounds), ...textBox(ink ?? [0,0,0,0]), Number(ink != null), gap, border]));
        if (!glyphs.every(Number.isFinite)) throw new RangeError("invalid text cell");
        return glyphs;
    }

    function scanline(fn, values, ...args) {
        const input = new Uint8Array(Float64Array.from(values).buffer);
        return new Float64Array(compileBytes(input, (ptr, len, out) =>
            fn(ptr, len / 8, ...args, out)).buffer);
    }
    function rows(data, width) {
        return Array.from({length: data.length / width}, (_, i) => Array.from(data.subarray(i * width, (i + 1) * width)));
    }
    function fields(records, width) {
        if (records.some(r => r.length !== width)) throw new RangeError("invalid scanline record");
        return records.flatMap(r => Array.from(r));
    }

    function pulseFields(pulses) {
        return pulses.flatMap(p => {
            if (p.type === "linear") return [0, p.start, p.duration, p.duration * p.peakAt, p.peakAt, p.peak];
            if (p.type === "zoom") return [1, p.start, p.duration, p.note, Math.max(p.note, .001), p.exponent];
            throw new RangeError("unknown scanline pulse");
        });
    }

    function wipeKeys({body, drawing = body, glyphLeft = 0, scale = 1, origin = 0, delay = 0,
        padding = 0, feather = 0, edgeDuration = .02, reverse = false, waiting = false,
        vertical = false, passes}, invoke) {
        if (body.length !== 2 || drawing.length !== 2 || !passes.length || passes.some(p => p.length !== 3)) {
            throw new RangeError("invalid lyric wipe region or passes");
        }
        const values = Float64Array.from([origin, delay, body[0], body[1] - body[0], ...drawing,
            glyphLeft, scale, padding, feather, edgeDuration, ...passes.flatMap(p => Array.from(p))]);
        const flags = Number(reverse) | Number(waiting) << 1 | Number(vertical) << 2;
        return compileBytes(new Uint8Array(values.buffer), (ptr, n, out) =>
            invoke(ptr, n/8, flags, out));
    }

    function planScanlinePaint(style) {
        const input = new TextEncoder().encode(JSON.stringify(style, sceneValue));
        return JSON.parse(responseText(compileBytes(input, core.kara_scanline_paint)));
    }

    function bandTables(data, header) {
        const values = new Float64Array(data.buffer);
        const paths = [], tables = [];
        let pairOffset = 0;
        for (let i = header + 1; i < values.length;) {
            const count = values[i++];
            const keys = rows(values.subarray(i, i + 3 * count), 3);
            i += 3 * count;
            tables.push(data.subarray(i * 8, (i + 4 * count) * 8));
            paths.push({keys, front: {trackRange: [pairOffset, count]},
                inverseScale: {trackRange: [pairOffset + count, count]}});
            pairOffset += 2 * count;
            i += 4 * count;
        }
        const paintKeyData = new Uint8Array(pairOffset * 16);
        let offset = 0;
        for (const table of tables) {
            paintKeyData.set(table, offset);
            offset += table.byteLength;
        }
        return {disjoint: Boolean(values[header]), paths, paintKeyData};
    }

    const scanlineRows = new FinalizationRegistry(handle => core.kara_scanline_row_free(handle));
    function prepareScanlineRow({units, glyphs, reverse = false, transformed = false}) {
        const source = new TextEncoder().encode(JSON.stringify({units, glyphs, reverse, transformed}, sceneValue));
        let handle = withBytes(source.length, ptr => {
            new Uint8Array(core.memory.buffer, ptr, source.length).set(source);
            return core.kara_scanline_row(ptr, source.length);
        });
        if (!handle) throw new RangeError("invalid scanline row");
        const row = {
            bands(glyph, {bounds, origin = 0, glyphX = 0, scale = 1, resume, width, pulses = []}) {
                if (!Number.isInteger(glyph) || glyph < 0 || glyph > 0xffffffff || bounds.length !== 2) {
                    throw new RangeError("invalid scanline glyph or bounds");
                }
                const input = Float64Array.from([...bounds, origin, glyphX, scale, ...pulseFields(pulses)]);
                if (!Number.isFinite(width) || (resume != null && !Number.isFinite(resume))) {
                    throw new RangeError("invalid scanline width or resume time");
                }
                if (!handle) throw new TypeError("scanline row is closed");
                const data = compileBytes(new Uint8Array(input.buffer), (ptr, n, out) =>
                    core.kara_scanline_row_bands(handle, glyph, ptr, resume ?? 0, Number(resume != null),
                        width, ptr + 40, n / 8 - 5, out));
                return bandTables(data, 0);
            },
            paint(glyph, {ink, cellTop, position, scale = [1, 1], slope = 0, pivotY = 0, origin = 0,
                          width, resume, pulses = []}, style = {}) {
                if (!Number.isSafeInteger(glyph) || glyph < 0 || glyph > 0xffffffff || ink.length !== 4 ||
                    position.length !== 2 || scale.length !== 2 || (resume != null && !Number.isFinite(resume))) {
                    throw new RangeError("invalid scanline glyph geometry");
                }
                if (!handle) throw new TypeError("scanline row is closed");
                const plan = planScanlinePaint({...style, transformed});
                const fields = Float64Array.from([...ink, cellTop, ...position, ...scale, slope, pivotY,
                    origin, width, plan.padding, ...pulseFields(pulses)]);
                const data = compileBytes(new Uint8Array(fields.buffer), (ptr, n, out) =>
                    core.kara_scanline_glyph_bands(handle, glyph, ptr, n / 8, resume ?? 0, Number(resume != null), out));
                const result = bandTables(data, 2);
                const localRows = Array.from(new Float64Array(data.buffer, 0, 2));
                const choices = result.paths.length ? (result.disjoint ? plan.disjoint : plan.overlapping) : [];
                const layers = choices.map(({fullHeight, ...layer}) => ({
                    ...layer, rows:fullHeight ? [-65536, 65536] : localRows,
                }));
                return {...result, pen:plan.pen, layers, rows:localRows};
            },
            close() {
                if (!handle) return;
                scanlineRows.unregister(row);
                core.kara_scanline_row_free(handle);
                handle = 0;
            },
        };
        scanlineRows.register(row, handle, row);
        return row;
    }

    // Typed public document fields share Python's names and millisecond clocks.
    // Raw source records and custom columns retain their original ordering.
    function parseDocument(text) {
        const output = compileBytes(new TextEncoder().encode(text), (ptr, len, out) => core.kara_document(ptr, len, out, 1));
        const {meta, records} = JSON.parse(responseText(output));
        function numeric(value) {
            if (typeof value !== "object") return value;
            return "integer" in value ? BigInt(value.integer) : Number(value.float);
        }
        meta.res_x = numeric(meta.res_x);
        meta.res_y = numeric(meta.res_y);
        return {meta, records: records.map(record => {
            if (typeof record === "string") return record;
            const [kind, entries, values] = record;
            const fields = Object.fromEntries(entries);
            const keys = Object.keys(fields);
            const fieldOrder = entries.map(([key]) => key);
            for (const key of Object.keys(values)) values[key] = numeric(values[key]);
            return keys.some((key, i) => key !== fieldOrder[i])
                ? {kind, ...values, fields, fieldOrder} : {kind, ...values, fields};
        })};
    }

    function cuePlan(operation, options) {
        const input = new TextEncoder().encode(JSON.stringify({...options, operation}, sceneValue));
        return JSON.parse(responseText(compileBytes(input, core.kara_cue_plan)));
    }

    function assTags(request) {
        const bytes = new TextEncoder().encode(JSON.stringify(request, sceneValue));
        return responseText(compileBytes(bytes, core.kara_serialize_ass));
    }

    function writeDocument({records, ...options}) {
        const rows = records.map(record => {
            if (typeof record === "string") return record;
            const {kind, fields = {}, fieldOrder, ...values} = record;
            const keys = fieldOrder
                ? [...new Set([...fieldOrder.filter(key => Object.hasOwn(fields, key)), ...Object.keys(fields)])]
                : Object.keys(fields);
            return [kind, keys.map(k => [k, fields[k]]), values];
        });
        const input = JSON.stringify({...options, records: rows}, (_key, v) => {
            if (typeof v === "bigint" || (Number.isInteger(v) && !Number.isSafeInteger(v))) {
                return BigInt(v).toString();
            }
            if (typeof v === "number" && !Number.isFinite(v)) return String(v).toLowerCase().replace("infinity", "inf");
            return v;
        });
        return responseText(compileBytes(new TextEncoder().encode(input), core.kara_serialize_ass));
    }

    return {
        // Resolved ASS visual fields use script pixels and milliseconds for move/tween clocks.
        assVisualText(event) { return assTags({operation:"visual", event}); },
        assTweenTag(tween) { return assTags({operation:"tween", tween}); },
        planAssRectangle(plan) { return JSON.parse(assTags({operation:"rectangle", plan})); },
        assClipSections(knots, window, boundsAt, {clipErrorPx = .75, maxEvents = 25000} = {}) {
            const times = Float64Array.from(knots);
            if (window?.length !== 2 || typeof boundsAt !== "function" || !Number.isSafeInteger(maxEvents)
                || maxEvents < 1 || maxEvents > 0xffffffff) throw new RangeError("invalid ASS clip options");
            return withBytes(times.byteLength, ptr => {
                new Float64Array(core.memory.buffer, ptr, times.length).set(times);
                const cursor = core.kara_ass_edges_new(ptr, times.length, ...window, clipErrorPx, maxEvents) >>> 0;
                if (!cursor) throw new RangeError("invalid ASS clip knots, window or tolerance");
                try {
                    return withBytes(14 * 8, data => {
                        const pair = data + 12 * 8, sections = [];
                        const sample = (time, before, offset) => {
                            const values = boundsAt(time, before);
                            if (values?.length !== 4) throw new RangeError("expected four ASS clip edges");
                            new Float64Array(core.memory.buffer, data + offset * 8, 4).set(values);
                        };
                        let status = core.kara_ass_edges_step(cursor, 0, pair);
                        while (status & 1) {
                            const [a,b] = new Float64Array(core.memory.buffer, pair, 2);
                            sample(a, false, 0);
                            sample(b, true, 8);
                            sample((a+b)/2, false, 4);
                            status = core.kara_ass_edges_step(cursor, data, pair);
                            if (status === -2) throw new RangeError("clip exceeds tolerance at ASS time resolution");
                            if (status === -3) throw new RangeError("native clip event budget exceeded");
                            if (status < 0) throw new RangeError("invalid ASS clip bounds");
                            if (status & 2) sections.push([a,b]);
                        }
                        return sections;
                    });
                } finally {
                    core.kara_ass_edges_free(cursor);
                }
            });
        },


        // Source positions are Unicode code points. Bounds are [left, top, width, height].
        measureTextRanges({cells, length, ranges = [], units = [], studio = false, rightToLeft = false}) {
            if (!Number.isSafeInteger(length) || length < 0 || length > 0xffffffff) throw new RangeError("invalid text length");
            const glyphs = measuredTextCells(cells);
            const requests = Float64Array.from(ranges.flatMap(({start, end, glyph}) =>
                [start, end, Number(glyph != null), glyph?.gap ?? 0, ...textBox(glyph?.bounds ?? [0,0,0,0])]));
            if (!requests.every(Number.isFinite)) throw new RangeError("invalid text cell");
            return withBytes(glyphs.byteLength, ptr => {
                new Float64Array(core.memory.buffer, ptr, glyphs.length).set(glyphs);
                const boxes = batch(requests, 8, 5, (q, out, count) =>
                    core.kara_text_bounds(ptr, cells.length, q, count, length, Number(studio) | Number(rightToLeft) << 1, out));
                const bounds = rows(boxes.values, 5).map(([status, ...rect]) => {
                    if (status < 0) throw new RangeError("text range outside source");
                    if (!status) throw new RangeError("range boundary splits a shaped cluster");
                    return rect;
                });
                const intervals = Float64Array.from(fields(units, 2));
                if (!intervals.every(Number.isFinite)) throw new RangeError("invalid lyric unit");
                const bytes = compileBytes(new Uint8Array(intervals.buffer), (q, n, out) =>
                    core.kara_text_units(ptr, cells.length, q, n / 16, out));
                const members = new Uint32Array(bytes.buffer);
                const owners = Array.from(members.subarray(0, cells.length), v => v === 0xffffffff ? null : v);
                let offset = cells.length;
                const grouped = units.map(() => {
                    const split = Boolean(members[offset]), end = offset + 2 + members[offset + 1];
                    const indices = Array.from(members.subarray(offset + 2, end));
                    offset = end;
                    return {split, indices};
                });
                return {bounds, owners, units: grouped};
            });
        },

        mergeColorStrips(tracks) {
            if (tracks.length < 2) return null;
            const buffers = tracks.map(rectangleBytes);
            const strips = buffers.length, stride = buffers[0].byteLength, count = stride / 40;
            if (!count || buffers.some(t => t.byteLength !== stride)) return null;
            const width = strips + 4, outputBytes = 8 * width * count, inputBytes = stride * strips;
            return withBytes(inputBytes + outputBytes + strips * 4, p => {
                const output = p + inputBytes, order = output + outputBytes;
                const input = new Uint8Array(core.memory.buffer, p, inputBytes);
                buffers.forEach((bytes, i) => input.set(bytes, i * stride));
                const status = core.kara_merge_color_strips(p, strips, count, order, output);
                if (status < 0) throw new RangeError("invalid color strip rectangle track");
                if (!status) return null;
                return {order: Array.from(new Uint32Array(core.memory.buffer, order, strips)),
                    keys: rows(new Float64Array(core.memory.buffer, output, count * width), width).map(([t,...edges]) => [t,edges])};
            });
        },

        prepareTextRange({cells, length, start, end}) {
            if (![length, start, end].every(Number.isSafeInteger) || length < 0 || length > 0xffffffff) {
                throw new RangeError("invalid text range");
            }
            const glyphs = Float64Array.from(cells.flatMap(({start, end, bounds, position, penOffset, layoutScale = [1,1]}) => {
                if (bounds?.length !== 4 || layoutScale.length !== 2) throw new RangeError("invalid text cell geometry");
                const [x,,w,h] = bounds;
                return [start, end, x, w, h, position?.[0] ?? (x + (penOffset?.[0] ?? 0)), ...layoutScale];
            }));
            if (!glyphs.every(Number.isFinite)) throw new RangeError("invalid text cell");
            const {values, status} = batch(glyphs, 8, 4, (p, out, n) => core.kara_prepare_text_range(p, n, length, start, end, out));
            if (status === -1) throw new RangeError("text range outside source");
            if (status === -2) throw new RangeError("range boundary splits a shaped cluster");
            if (status < 0) throw new RangeError("invalid measured glyph range");
            const plan = values.slice(0, status * 4);
            const indices = Object.freeze(Array.from({length: status}, (_, i) => plan[4*i]));
            return {indices, boundsAt(transformAt) {
                const matrices = Float64Array.from(indices.flatMap(i => {
                    const m = transformAt(i);
                    if (m?.length !== 6) throw new RangeError("expected a six-value affine transform");
                    return Array.from(m);
                }));
                return withBytes(plan.byteLength + matrices.byteLength + 32, p => {
                    const m = p + plan.byteLength, out = m + matrices.byteLength;
                    new Float64Array(core.memory.buffer, p, plan.length).set(plan);
                    new Float64Array(core.memory.buffer, m, matrices.length).set(matrices);
                    if (!core.kara_posed_text_bounds(p, m, status, out)) throw new RangeError("nonfinite transformed text bounds");
                    return Array.from(new Float64Array(core.memory.buffer, out, 4));
                });
            }};
        },

        layoutRuby({rubyGap = 6, ...layout}) {
            const data = new TextEncoder().encode(JSON.stringify({rubyGap, ...layout}));
            return JSON.parse(responseText(compileBytes(data, core.kara_ruby_layout)));
        },

        // Each shaped cell supplies its pen, allocation, ink and absolute baseline in script pixels.
        placeMeasuredRows({body, readings = [], units, spaceWidthPercent = 0, allowBiting = false,
            minOutlineGap = null, reservedBorder = 0, secondaryWidth = 0, rubyGap = 6,
            groupBaseline = false, rightToLeft = false, bodySpaced = false}) {
            if (minOutlineGap != null && minOutlineGap < 0) throw new RangeError("negative outline clearance");
            const flags = Number(rightToLeft) | Number(groupBaseline) << 1 | Number(allowBiting) << 2 | Number(bodySpaced) << 3;
            const input = [flags, spaceWidthPercent, minOutlineGap ?? -1, reservedBorder, secondaryWidth, rubyGap, units.length];
            for (const {start, end, join = false, spill = false} of units) {
                input.push(start, end, Number(join) | Number(spill) << 1);
            }
            const vector = (v, size) => {
                if (v?.length !== size) throw new RangeError("invalid measured glyph vector");
                return v;
            };
            const write = ({bounds, cells}) => {
                input.push(cells.length, ...vector(bounds, 4));
                for (const c of cells) {
                    if (typeof c.text !== "string") throw new TypeError("expected shaped glyph text");
                    const kind = c.text === " " ? 0 : Array.from(c.text).length === 1 ? 1 : 2;
                    const flags = Number(c.ink != null) | Number(c.italicScale != null) << 1;
                    input.push(c.start, c.end, flags, kind, ...vector(c.italicScale ?? [1,1], 2),
                        c.baseline ?? 0, c.border ?? 0, c.em, c.spacing ?? 0, ...vector(c.position, 2),
                        c.gap ?? 0, c.fontAdvance ?? -1, ...vector(c.bounds, 4), ...vector(c.ink ?? [0,0,0,0], 4));
                }
            };
            write(body);
            for (const row of readings) { input.push(row.unit); write(row); }
            if (!input.every(Number.isFinite)) throw new RangeError("nonfinite measured row");
            const encoded = new Uint8Array(Float64Array.from(input).buffer);
            const reply = compileBytes(encoded, (ptr, len, out) => core.kara_measured_rows(ptr, len / 8, out));
            const values = new Float64Array(hookBytes(reply).slice().buffer);
            let pos = 0;
            const take = n => { const result = Array.from(values.subarray(pos, pos+n)); pos += n; return result; };
            const read = row => ({bounds:take(4), cells:row.cells.map(c => {
                const sourceUnits = take(2), position = take(2), [gap, advance] = take(2);
                const bounds = take(4), ink = take(4);
                return {sourceUnits, position, gap, fontAdvance:advance === -1 ? null : advance,
                    bounds, ink:c.ink == null ? null : ink};
            })});
            return {bounds:take(4), body:read(body), readings:readings.map(read)};
        },

        planTransitionOrnaments({display, entry = "none", exit = "none", entryDuration = 0,
            exitDuration = 0, stagger = 7/12, exitUnit = "preset", glyphs = []}) {
            if (exitUnit !== "preset" && exitUnit !== "character") throw new RangeError("invalid transition unit");
            const ornaments = {display, entry: [entry, entryDuration], exit: [exit, exitDuration], stagger,
                individualExit: exitUnit === "character", glyphs: glyphs.map(({reading = false, host}) => [reading, host])};
            return JSON.parse(responseText(compileBytes(new TextEncoder().encode(JSON.stringify({ornaments})),
                core.kara_transitions)));
        },

        planKaraokeTransitions({entry = "fade", exit = "fade", entryDuration = .3, exitDuration = .3,
            entryUnit = "preset", exitUnit = "preset", zoom = false, timing, display, stagger = 7/12,
            adaptive = false, glyphs = [], targets, height, seed = 0, row = 0}) {
            if (![entryUnit, exitUnit].every(u => u === "preset" || u === "character")) {
                throw new RangeError("invalid transition unit");
            }
            const request = data => JSON.parse(responseText(compileBytes(
                new TextEncoder().encode(JSON.stringify(data, sceneValue)), core.kara_transitions)));
            const [entrance, departure, release] = request({entry, exit, entryDuration, exitDuration, zoom, timing});
            let geometry;
            if (targets !== undefined) {
                const root = targets.targets.find(t => t.role === "line");
                const cells = targets.targets.filter(t => t.role === "character" || t.role === "ruby");
                if (!root || !Number.isFinite(height) || height <= 0 || !Number.isSafeInteger(seed)
                    || !Number.isSafeInteger(row) || row < 0 || glyphs.length) {
                    throw new RangeError("measured transitions need a line catalog, positive script height and integer seed and row");
                }
                const cell = t => [t.center, t.baseline == null ? t.center : [t.cellLeft,t.baseline],
                    t.emSize, t.cellRight ?? t.center[0], t.bodyDelta ?? null, t.readingEdges ?? null];
                glyphs = cells.map(t => ({reading:t.role === "ruby", host:t.host, unit:t.unit,
                    end:t.timing.length ? t.timing.reduce((last, s) => Math.max(last,s[1]),-Infinity) + (t.delay ?? 0) : null,
                    visible:t.visible ?? true}));
                geometry = {root:cell(root), cells:cells.map(cell), height, seed:seed >>> 0, zoom, row};
            }
            const planned = request({entry: [entry, entrance, entryUnit === "character"],
                exit: [exit, departure, exitUnit === "character"], first: timing[0], display, stagger, release, adaptive,
                glyphs: glyphs.map(({reading = false, host, unit = null, end = null, visible = true}) =>
                    [reading, host, unit, end, visible]), geometry});
            const rules = planned.map(record => {
                const [binding, motion] = geometry ? record : [record, undefined];
                const [index, entering, hide, at, duration, offset, host, glyphPivot, readingEdges, fitEnd] = binding;
                return {target: index < 0 ? "line" : index, effect: hide ? "hide" : entering ? entry : exit,
                    entering, at, duration, offset, hold: !hide, host, glyphPivot, readingEdges, fitEnd,
                    flexible: adaptive, ...(motion && {motion})};
            });
            return {entrance, exit: departure, release, rules};
        },

        cueIcon(shape, size = 1) {
            const name = new TextEncoder().encode(shape);
            return readPath(responseBytes(compileBytes(name, (ptr, n, out) => core.kara_cue_icon(ptr,n,out,size,size,0))));
        },

        spritePath(kind) {
            const name = new TextEncoder().encode(kind);
            return readPath(responseBytes(compileBytes(name, (ptr,n,out) => core.kara_cue_icon(ptr,n,out,1,1,1))));
        },

        sweepFront(keys, options = {}) { return cuePlan("front", {...options, keys}); },
        planParticle(options) {
            const bytes = new TextEncoder().encode(JSON.stringify(options, sceneValue));
            return JSON.parse(responseText(compileBytes(bytes, core.kara_particle_plan)));
        },
        planCueClock(options = {}) { return cuePlan("clock", options); },
        layoutCues(options) { return cuePlan("layout", options); },
        placeRowCues(options) { return cuePlan("row", options); },
        cueReleases(lifetime, reservations) { return cuePlan("releases", {lifetime, reservations}); },
        planBarsCue(options) { return cuePlan("bars", options); },
        planTextCue(options) { return cuePlan("text", options); },
        planWipeCue(options) { return cuePlan("wipe", options); },
        planSignalCue(options) { return cuePlan("signal", options); },
        planVolumeCue(options) { return cuePlan("volume", options); },

        previewSlice(options) {
            return JSON.parse(responseText(compileBytes(new TextEncoder().encode(JSON.stringify(options)), core.kara_preview_slice)));
        },

        sampleTimes(start, end, fps, breakpoints = []) {
            const data = new Uint8Array(Float64Array.from(breakpoints).buffer);
            const bytes = compileBytes(data, (ptr, n, size) =>
                core.kara_sample_times(start, end, fps, ptr, n / 8, size));
            return new Float64Array(bytes.buffer);
        },

        sampleColorRamp(stops, position) {
            const data = new Uint8Array(stops.length * 12);
            const view = new DataView(data.buffer);
            stops.forEach(([t, rgb], index) => {
                if (!Number.isInteger(rgb) || rgb < 0 || rgb > 0xffffff) throw new RangeError("invalid RGB color");
                view.setFloat64(index * 12, t, true);
                view.setUint32(index * 12 + 8, rgb, true);
            });
            return withBytes(data.length, ptr => {
                new Uint8Array(core.memory.buffer, ptr, data.length).set(data);
                const color = core.kara_sample_ramp(ptr, data.length, position);
                if (color < 0) throw new RangeError("expected strictly ordered color stops and a finite position");
                return color;
            });
        },

        planTrackWindow({rules = [], scheduled = [], ...request}) {
            const clocks = xs => xs.map(({at, duration, offset = 0, cue = false, flexible = false}) =>
                [at, duration, offset, cue, flexible]);
            const input = new TextEncoder().encode(JSON.stringify({...request, rules: clocks(rules), scheduled: clocks(scheduled)}));
            return JSON.parse(responseText(compileBytes(input, core.kara_track_window)));
        },

        fitTransitions({timing: [first, last], display: [start, stop], entrance = 0, exit = 0, adaptive = true}) {
            return withBytes(16, out => {
                if (core.kara_transition_fit(first, last, start, stop, entrance, exit, Number(adaptive), out))
                    throw new RangeError("invalid row transition window");
                return Array.from(new Float64Array(core.memory.buffer, out, 2));
            });
        },

        scanlineClock(notes, complete) {
            const clock = scanline(core.kara_scanline_clock, [complete ?? 0, ...fields(notes, 2)], Number(complete != null));
            return {first: clock[0] ?? null, releases: rows(clock.subarray(1), 2)};
        },
        scanlineSweeps({notes, left, width, delay = 0, first = null, firstPixel = .5,
            previous = [], releases = [], reverse = false}) {
            const data = [left, width, delay, first ?? 0, firstPixel, ...fields(notes, 4),
                ...fields(previous, 4), ...fields(releases, 2)];
            return rows(scanline(core.kara_scanline_sweeps, data, notes.length, previous.length,
                Number(first != null) | Number(reverse) << 1), 4);
        },
        scanlinePaths({movements, neighbors = [], bounds, origin = 0, glyphX = 0, scale = 1, resume}) {
            if (bounds.length !== 2) throw new RangeError("invalid scanline bounds");
            const data = [...bounds, origin, glyphX, scale, resume ?? 0, ...fields(movements, 4), ...fields(neighbors, 4)];
            const paths = scanline(core.kara_scanline_paths, data, movements.length, Number(resume != null));
            const result = [];
            for (let i = 0; i < paths.length;) {
                const end = i + 1 + 2 * paths[i];
                result.push(rows(paths.subarray(i + 1, end), 2));
                i = end;
            }
            return result;
        },
        scanlineStrips(path, {width, softness = 0, rows = [-65536, 65536],
            sides = false, sameCoverage = true, samePaint = true, reverse = false}) {
            if (!Array.isArray(path) || !path.length || path.some(key => key.length !== 3) || rows.length !== 2) {
                throw new RangeError("invalid scanline strip geometry or clocks");
            }
            const values = Float64Array.from(path.flatMap(key => Array.from(key)));
            const flags = Number(sides) | Number(sameCoverage) << 1 | Number(samePaint) << 2 | Number(reverse) << 3;
            const bytes = compileBytes(new Uint8Array(values.buffer), (ptr, n, out) =>
                core.kara_scanline_strips(ptr, n / 24, width, softness, rows[0], rows[1], flags, out));
            const fields = new DataView(bytes.buffer);
            const stride = 40 * (path.length + 3);
            const strips = [];
            for (let i = 0; i < bytes.length; i += stride) {
                strips.push({interval:[fields.getFloat64(i, true), fields.getFloat64(i+8, true)],
                    strength:fields.getFloat64(i+16, true), sungPaint:Boolean(fields.getFloat64(i+24, true)),
                    sungHost:Boolean(fields.getFloat64(i+32, true)), clip:{bounds:[0, 0, 1, 1], space:"local",
                        keyData:bytes.subarray(i+40, i+stride)}});
            }
            return strips;
        },

        scanlineBand(path, {scale = 1, origin = 0, width, pulses = []}) {
            return rows(scanline(core.kara_scanline_band, [scale, origin, width, ...fields(path, 2), ...pulseFields(pulses)], path.length), 3);
        },

        // Targets share an animation clip when lifetime and time origin agree.
        fitLyricRow,

        bindLyricRules(rules, fit) {
            const nodes = [];
            const indexed = rules.map(rule => ({...rule, targets:rule.targets.map(target => nodes.push(target) - 1)}));
            const {rules:fitted, timelines} = fitLyricRow(indexed, nodes, fit);
            return fitted.map((plan, i) => plan && {...plan, clips:indexed[i].targets.map(index => {
                const {clock,start,duration} = timelines[index][0];
                return {id:nodes[index].id, clock, start, duration};
            })});
        },

        bindVisualTimelines(clips, nodes) {
            const catalog = clipRecords(clips);
            const data = new Uint8Array(nodes.reduce((n, node) => n + 24 + node.clips.length * 4, catalog.length));
            data.set(catalog);
            const view = new DataView(data.buffer);
            let cursor = catalog.length;
            for (const {start, end, origin = start, clips: ids, referenceChannels = []} of nodes) {
                if (!Number.isFinite(origin) || !Number.isFinite(end)) throw new RangeError("invalid visual clock");
                view.setFloat64(cursor, origin, true);
                view.setFloat64(cursor + 8, end, true);
                view.setUint32(cursor + 16, channelMask(referenceChannels), true);
                view.setUint32(cursor + 20, ids.length, true);
                cursor += 24;
                for (const id of ids) {
                    if (!Number.isSafeInteger(id) || id < 0 || id >= clips.length) throw new RangeError("invalid clip index");
                    view.setUint32(cursor, id, true);
                    cursor += 4;
                }
            }
            const result = compileBytes(data, (ptr, len, out) => core.kara_bind_visual_timelines(
                ptr, clips.length, ptr + catalog.length, len - catalog.length, out));
            const words = new Uint32Array(result.buffer);
            cursor = 1;
            const timelines = Array.from({length:words[0]}, () => {
                const length = words[cursor++];
                const timeline = Object.freeze(Array.from(words.subarray(cursor, cursor + length), id => clips[id]));
                cursor += length;
                return timeline;
            });
            return nodes.map(({id}) => {
                const slot = words[cursor++], status = words[cursor++];
                if (status === 65536) throw new RangeError("reference and local animation write the same channel");
                if (status === 131072) throw new RangeError(id + ": animation starts before absolute time zero");
                if (status === 196608) throw new RangeError(id + ": animation extends beyond lifetime");
                if (status) throw new RangeError("overlapping animation channels: " +
                    channels.filter((_, i) => status & (1 << i)).join(", "));
                return timelines[slot];
            });
        },

        rectangleAt(keys, time, {before = false} = {}) {
            const rows = rectangleBytes(keys);
            return withBytes(rows.length + 32, ptr => {
                new Uint8Array(core.memory.buffer, ptr, rows.length).set(rows);
                const out = ptr + rows.length, count = rows.length / 40;
                if (core.kara_validate_rectangles(ptr, count) ||
                    core.kara_rectangle_at(ptr, count, time, Number(Boolean(before)), out)) {
                    throw new RangeError("invalid rectangle keyframes or sample time");
                }
                return Array.from(new Float64Array(core.memory.buffer, out, 4));
            });
        },

        releaseRectangles,

        planGlyphPaintEdits({inks, edits}) {
            const masks = [], sources = new Map(), materials = [];
            const nodes = inks.map(({keys, origin = 0}) => {
                if (keys == null) return [null, origin];
                if (!sources.has(keys)) {
                    sources.set(keys, masks.length);
                    masks.push(keys);
                }
                return [sources.get(keys), origin];
            });
            const operations = edits.map(edit => {
                if (!Object.hasOwn(edit, "tint")) return edit;
                if (Object.keys(edit).length !== 1) throw new RangeError("invalid glyph paint edit");
                const [material, slots] = edit.tint;
                const index = materials.push(material) - 1;
                return {tint: [index, slots]};
            });
            const input = new TextEncoder().encode(JSON.stringify({inks:nodes, edits:operations}));
            const [changes, releases] = JSON.parse(responseText(compileBytes(input, core.kara_glyph_paint_edits)));
            const tracks = releaseRectangles(releases.map(([index, origin, times]) => ({keys:masks[index], origin, times})));
            return changes.map(([index, scaleBorder, mask, tints]) => ({
                index, scaleBorder, keyData: mask === null ? null : tracks[mask], tints: tints.map(t => materials[t]),
            }));
        },

        cutScanlineMasks(left, right, paths, {width, rows} = {}) {
            if (rows != null && rows.length !== 2) throw new RangeError("invalid scanline mask rows");
            const sources = [rectangleBytes(left), rectangleBytes(right)];
            const args = rows == null ? [] : Array.from(rows);
            for (const {keys} of paths) {
                args.push(keys.length);
                for (const key of keys) {
                    if (key.length !== 3) throw new RangeError("invalid scanline path");
                    args.push(...key);
                }
            }
            const offset = sources[0].length + sources[1].length;
            const input = new Uint8Array(offset + 8 * args.length);
            input.set(sources[0]);
            input.set(sources[1], sources[0].length);
            new Float64Array(input.buffer, offset).set(args);
            const tracks = rectangleTracks(compileBytes(input, (ptr, n, out) =>
                core.kara_cut_scanline_masks(ptr, n, sources[0].length/40, sources[1].length/40,
                    width, Number(rows != null), out)));
            if (rows == null) return {left:{outside:tracks[0]}, right:{outside:tracks[1]}};
            return {left:{outside:tracks[0], above:tracks[1], below:tracks[2]},
                right:{outside:tracks[3], above:tracks[4], below:tracks[5]}};
        },

        editRectangle,

        retimeGlyphInks(inks, previous, display, {trim = true} = {}) {
            return inks.map(ink => {
                const [start, end] = ink.lifetime;
                const origin = ink.origin ?? start;
                let first = 0, last = 0, flags = Number(ink.origin != null) | Number(trim) << 2;
                if (ink.keys != null) {
                    const bytes = rectangleBytes(ink.keys);
                    if (validateRectangleBytes(bytes)) throw new RangeError("invalid glyph mask");
                    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
                    first = view.getFloat64(0, true);
                    last = view.getFloat64(bytes.length - 40, true);
                    flags |= 2;
                }
                const status = core.kara_retime_glyph(previous[0], previous[1], display[0], display[1],
                    start, end, origin, first, last, flags);
                if (status === 0) return ink;
                if (status === 3) throw new RangeError("clock origin must be nonnegative and no later than display end");
                if (status === 4) throw new RangeError("clip breakpoint outside object lifetime");
                if (status < 0) throw new RangeError("invalid glyph display or mask clock");
                const result = {...ink, lifetime:[...display], origin};
                if (status === 2) result.keys = editRectangle(ink.keys, {type:"trimEnd", time:display[1] - origin});
                return result;
            });
        },

        // Each pass gives its absolute start, end and destination in body coordinates.
        // The resulting local rectangle keys can be passed directly as a draw's clip.
        highlightWipe(options, {packed = false} = {}) {
            const bytes = wipeKeys(options, core.kara_lyric_wipe);
            if (packed) return {space: "local", bounds: [0, 0, 1, 1], keyData: bytes};
            const keys = new Float64Array(bytes.buffer);
            return {space: "local", bounds: [0, 0, 1, 1],
                keys: Array.from({length: keys.length/5}, (_, i) => [keys[i*5], Array.from(keys.subarray(i*5+1, i*5+5))])};
        },

        prepareLyricFront(cells, {vertical = false} = {}) {
            const data = Float64Array.from(cells.flatMap(({bounds, body, drawing}) => {
                if (bounds.length !== 4 || body.length !== 2 || drawing.length !== 2) {
                    throw new RangeError("invalid lyric front cell");
                }
                return [...bounds, ...body, ...drawing];
            }));
            const count = cells.length;
            return edge => withBytes(data.byteLength + 16, p => {
                new Float64Array(core.memory.buffer, p, data.length).set(data);
                const out = p + data.byteLength;
                if (core.kara_project_front(p, count, edge, Number(Boolean(vertical)), out)) {
                    throw new RangeError("invalid measured lyric front");
                }
                return Array.from(new Float64Array(core.memory.buffer, out, 2));
            });
        },

        highlightWipeLayers(options, {haloPadding} = {}) {
            const halo = haloPadding !== undefined;
            const data = wipeKeys(options, (ptr, n, flags, out) => core.kara_lyric_wipe_layers(
                ptr, n, flags | (halo ? 8 : 0), haloPadding ?? 0, out));
            const count = data.byteLength / (halo ? 96 : 80), width = count * 40;
            const clip = offset => ({space:"local", bounds:[0, 0, 1, 1], keyData:data.subarray(offset, offset + width)});
            return {waiting:clip(0), sung:clip(width), ...(halo ? {
                paintKeyData:data.subarray(2 * width), front:{trackRange:[0, count]},
            } : {})};
        },

        replacementClock({fragment, passes, delay = 0, reverse = false}) {
            const input = new TextEncoder().encode(JSON.stringify({fragment, passes, delay, reverse}, sceneValue));
            return JSON.parse(responseText(compileBytes(input, core.kara_replacement_clock)));
        },

        replacementPaint({points, ink, glyphs, slope = 0, padding = 0, reverse = false}) {
            const input = Float64Array.from([slope, padding, ...fields(ink, 4), ...fields(glyphs, 7), ...fields(points, 2)]);
            const data = compileBytes(new Uint8Array(input.buffer), (ptr, n, out) =>
                core.kara_replacement_paint(ptr, n / 8, ink.length, glyphs.length, Number(reverse), out));
            const axes = new Float64Array(data.buffer, 0, glyphs.length * 2);
            return {glyphs: rows(axes, 2).map((axis, i) =>
                ({axis, front: {trackRange: [i * points.length, points.length]}})),
                paintKeyData: data.subarray(axes.byteLength)};
        },

        highlightWipeFront(options) {
            const paintKeyData = wipeKeys(options, core.kara_lyric_wipe_front);
            return {paintKeyData, front: {trackRange: [0, paintKeyData.byteLength / 16]}};
        },

        // Return half-open authored spans and declaration-order clip indices,
        // including inherited clocks and held compositional clips.
        motionIntervals(first, stop, clips) {
            const input = new Uint8Array(clips.length * 32);
            const clock = new DataView(input.buffer);
            clips.forEach(({origin = 0, start, end, varies = true, compose = false, hold = true}, i) => {
                clock.setFloat64(i * 32, origin, true);
                clock.setFloat64(i * 32 + 8, start, true);
                clock.setFloat64(i * 32 + 16, end, true);
                clock.setUint32(i * 32 + 24, Number(varies) | Number(compose) << 1 | Number(hold) << 2, true);
            });
            const bytes = compileBytes(input, (ptr, n, out) => core.kara_motion_intervals(ptr, n/32, first, stop, out));
            const data = new DataView(bytes.buffer);
            const spans = [];
            for (let i = 0; i < bytes.length;) {
                const count = data.getUint32(i + 20, true);
                spans.push({first: data.getFloat64(i, true), stop: data.getFloat64(i + 8, true),
                    composed: Boolean(data.getUint32(i + 16, true)),
                    active: Array.from({length: count}, (_, j) => data.getUint32(i + 24 + j * 4, true))});
                i += 24 + 4 * count;
            }
            return spans;
        },

        interpolateState(base, target, progress) {
            if (!Number.isFinite(progress)) throw new RangeError("invalid patch progress");
            const incoming = encodeBase(base), values = new Float64Array(19);
            let mask = 0;
            for (const [key, value] of Object.entries(target)) {
                writeChannel(values, key, value, false);
                mask |= 1 << channels.indexOf(key);
            }
            const size = incoming.byteLength;
            return withBytes(3 * size, ptr => {
                new Float64Array(core.memory.buffer, ptr, 19).set(incoming);
                new Float64Array(core.memory.buffer, ptr + size, 19).set(values);
                if (!core.kara_interpolate_state(ptr, ptr + size, mask, progress, ptr + 2 * size)) {
                    throw new RangeError("invalid sampled visual state");
                }
                return readState(base, mask, ptr + 2 * size);
            });
        },

        prepareTimeline,

        validateClips(clips) {
            const bytes = clipRecords(clips);
            checkClipChannels(bytes);
        },

        // Sample callbacks are pure functions of captured state and progress.
        // A fresh seek starts with the base channels, independent of playback history.
        evaluateClips(base, clips, time) {
            if (!Number.isFinite(time)) throw new RangeError("invalid seek time");
            const plan = compileBytes(clipRecords(clips), (ptr, len, out) =>
                core.kara_timeline_plan(ptr, len / 24, time, out));
            const view = new DataView(plan.buffer);
            const states = Array(clips.length + 1).fill(base);
            for (let pos = 0; pos < plan.length; pos += 20) {
                const target = view.getUint32(pos, true);
                const source = view.getUint32(pos + 4, true);
                const clip = clips[view.getUint32(pos + 8, true)];
                const value = clip.sample(states[source], view.getFloat64(pos + 12, true));
                const state = {...states[target]};
                for (const name of clip.channels) state[name] = value[name];
                states[target] = state;
            }
            return states[clips.length];
        },

        // Nodes are in containment order (parents first). References may
        // point forward. Visibility and dependency order use absolute seconds.
        planScene(nodes) {
            const ids = new Map(nodes.map((node, i) => [node.id, i]));
            if (ids.size !== nodes.length) throw new RangeError("duplicate object identity or group cycle");
            function index(id) {
                if (!ids.has(id)) throw new RangeError(`missing visual dependency ${id}`);
                return ids.get(id);
            }
            const refs = nodes.flatMap(node => (node.dependencies ?? []).map(index));
            const count = nodes.length;
            const windowsOffset = Math.ceil((count * 24 + refs.length * 4) / 8) * 8;
            const orderOffset = windowsOffset + count * 16;
            return withBytes(orderOffset + count * 4, ptr => {
                const view = new DataView(core.memory.buffer);
                nodes.forEach(({parent, dependencies = [], lifetime: [start, end]}, i) => {
                    const offset = ptr + i * 24;
                    view.setInt32(offset, parent == null ? -1 : index(parent), true);
                    view.setUint32(offset + 4, dependencies.length, true);
                    view.setFloat64(offset + 8, start, true);
                    view.setFloat64(offset + 16, end, true);
                });
                new Uint32Array(core.memory.buffer, ptr + count * 24, refs.length).set(refs);
                const status = core.kara_scene_plan(ptr, count, ptr + count * 24, refs.length,
                    ptr + windowsOffset, ptr + orderOffset);
                if (status < 0) throw new RangeError("invalid scene hierarchy");
                const order = new Uint32Array(core.memory.buffer, ptr + orderOffset, count);
                if (status) throw new RangeError("dependency cycle: " +
                    Array.from(order.subarray(0, status), i => nodes[i].id).join(", "));
                return {order: order.slice(),
                    windows: new Float64Array(core.memory.buffer, ptr + windowsOffset, count * 2).slice()};
            });
        },

        // Records: start, end, requiredStart, requiredEnd, preview, tail,
        // entrance, exit, lead, adaptive. Times are absolute seconds.
        // Output: row, start, end, previous/following adjustment line indices
        // (-1 when absent). A collision identifies both lines and the lane.
        schedule(lines, {rows = 1, available = false, resetOnLead = true, resetAfter = Infinity} = {}) {
            if (!Number.isSafeInteger(rows) || rows < 1 || !(resetAfter > 0)) {
                throw new RangeError("invalid row count or reset interval");
            }
            const {values, status} = batch(lines, 10, 5, (src, dst, count) =>
                core.kara_schedule(src, dst, count, Math.min(rows, count + 1), available, resetOnLead, resetAfter));
            if (status) {
                const i = status - 1;
                throw new RangeError(`line ${i}: row ${values[i * 5]} occupied by line ${values[i * 5 + 3]}`);
            }
            return values;
        },

        // Append one boundary field to each schedule input record:
        // 0 for continuous, 1 for a new page, 2 for a new section.
        // Output: page start index, physical row, display start and end.
        timedPages(lines, {rows = 2, anchor = "bottom", vertical = false, resetOnLead = true,
            syncEntry = true, syncEnding = false, syncEachPage = false, fillSection = true, laneGap = .30} = {}) {
            const anchorId = ["top", "center", "bottom"].indexOf(anchor);
            if (!Number.isInteger(rows) || rows < 1 || rows > 8 || anchorId < 0
                || !Number.isFinite(laneGap) || laneGap < 0) throw new RangeError("invalid page options");
            const flags = [vertical, resetOnLead, syncEntry, syncEnding, syncEachPage, fillSection]
                .reduce((bits, enabled, i) => bits | (Number(Boolean(enabled)) << i), 0);
            const {values, status} = batch(lines, 11, 4, (src, dst, count) =>
                core.kara_pages(src, dst, count, rows, anchorId, flags, laneGap));
            if (status) {
                const i = status - 1;
                throw new RangeError(`line ${i}: required window overlaps line ${values[i * 4 + 1]}`);
            }
            return values;
        },

        // Measured lyric lines: {timing: [start,end], display: [start,end],
        // bounds: [left,top,width,height]}. Callback-defined page boundaries
        // may be supplied as "page" or "section" on the next line.
        layoutRows(lines, region, {rows = 2, anchor = "bottom", vertical = false,
            smartHorizontal = "equal_margins", sectionGap = 4, laneGap = .30,
            resetOnLead = true, syncEntry = true, syncEnding = false,
            syncEachPage = false, fillSection = true, scriptHeight = region[3]} = {}) {
            const anchorId = ["top", "center", "bottom"].indexOf(anchor);
            const smart = ["none", "equal_margins", "center_position"].indexOf(smartHorizontal);
            if (!Number.isInteger(rows) || rows < 1 || rows > 8 || anchorId < 0 || smart < 0
                || !Number.isFinite(sectionGap) || sectionGap < 0 || !Number.isFinite(laneGap) || laneGap < 0
                || region.length !== 4 || !region.every(Number.isFinite) || region[2] <= 0 || region[3] <= 0
                || !Number.isFinite(scriptHeight) || scriptHeight <= 0) throw new RangeError("invalid layout options");
            const count = lines.length;
            const inputs = new Float64Array(22 * count + 5);
            const flags = [vertical, resetOnLead, syncEntry, syncEnding, syncEachPage, fillSection]
                .reduce((bits, enabled, i) => bits | (Number(Boolean(enabled)) << i), 0);
            for (let i = 0; i < count; ++i) {
                const {timing: [start, end], display: [preview, tail], bounds: [left, top, width, height],
                    entrance = 0, exit = 0, lead = false, adaptive = false,
                    required = [adaptive ? start : start - entrance, adaptive ? end : end + exit],
                    bodyWidth = width, em = height, lyricWidth = width,
                    metrics = [top, 0, height, 0]} = lines[i];
                if (i && start < lines[i - 1].timing[0]) throw new RangeError("layout lines must be in timing order");
                const automatic = (resetOnLead && lead) || (i && sectionGap && start - lines[i - 1].timing[1] > sectionGap);
                const boundary = ["none", "page", "section"].indexOf(lines[i].boundary ?? (automatic ? "section" : "none"));
                if (boundary < 0 || metrics.length !== 4 || required.length !== 2 || preview > required[0]
                    || required[1] > tail || end < start || tail < preview || entrance < 0 || exit < 0
                    || width < 0 || height < 0) throw new RangeError("invalid measured line");
                inputs.set([start, end, ...required, preview, tail, entrance, exit, lead, adaptive, boundary], 11 * i);
                inputs.set([left, top, width, height, bodyWidth, em, lyricWidth, ...metrics], 11 * (count + i));
            }
            inputs.set([...region, scriptHeight], 22 * count);
            if (!inputs.every(Number.isFinite)) throw new RangeError("layout requires finite measurements");
            return withBytes((inputs.length + count * 6) * 8, ptr => {
                new Float64Array(core.memory.buffer, ptr, inputs.length).set(inputs);
                const out = ptr + inputs.byteLength;
                const status = core.kara_layout_rows(ptr, ptr + 88 * count, out, count,
                    ptr + 176 * count, rows, anchorId, smart, flags, laneGap);
                const values = new Float64Array(core.memory.buffer, out, count * 6);
                if (status) throw new RangeError(`line ${status - 1}: required window overlaps line ${values[(status - 1) * 6 + 1]}`);
                return lines.map((line, i) => ({
                    id: line.id, row: values[i * 6 + 1],
                    display: [values[i * 6 + 2], values[i * 6 + 3]],
                    position: [values[i * 6 + 4], values[i * 6 + 5]],
                }));
            });
        },

        // Each line record appends track and source IDs, left/top/right/bottom,
        // lane gap and placed start/end to the ten schedule fields. Returns
        // (kind, previous, next, time1, time2) records. Kind 0 gives adjusted
        // tail and preview. Kind 1 gives a required overlap interval.
        trackHandoffs(lines) {
            if (!(lines instanceof Float64Array) || lines.length % 19 !== 0) {
                throw new TypeError("expected placed line records");
            }
            const bytes = new Uint8Array(lines.buffer, lines.byteOffset, lines.byteLength);
            const output = compileBytes(bytes, (ptr, len, size) => core.kara_track_handoffs(ptr, len / 152, size));
            return new Float64Array(output.buffer);
        },

        // Each input record contains the eight geometry/opacity channels
        // (x, y, scaleX, scaleY, skewX, skewY, rotation, opacity) and eight
        // arguments for the selected operation. Returns one pose per record.
        sampleAffine(kind, records) {
            const op = ["compose", "localTransform", "parentTransform", "tilt_pop", "spin_flip", "char_drip"]
                .indexOf(kind);
            if (op < 0) throw new RangeError("unknown affine operation");
            const {values, status} = batch(records, 16, 8, (src, dst, n) => core.kara_affine_samples(op, src, dst, n));
            if (status) throw new RangeError("invalid affine sample");
            return values;
        },

        // Sample a built-in program using the same parameter order as a glyph motion draw.
        sampleGlyph(effect, pose, progress, parameters) {
            if (pose.length !== 8) throw new RangeError("invalid glyph pose or parameters");
            const name = new TextEncoder().encode(effect);
            const fields = Float64Array.from([...pose, progress, ...parameters]);
            return withBytes(name.length, ptr => {
                new Uint8Array(core.memory.buffer, ptr, name.length).set(name);
                const {values, status} = batch(fields, fields.length, 8, (src, dst, n) =>
                    core.kara_glyph_samples(ptr, name.length, src, dst, n, parameters.length, 0));
                if (status) throw new RangeError("invalid glyph motion parameters or nonfinite sample");
                return values;
            });
        },

        glyphEnvelope(kind, {pose, pivot, parameters, basis, outer = [1, 0, 0, 1, 0, 0], inner = [1, 0, 0, 1, 0, 0]}) {
            const op = ["stretch", "spin_flip", "tilt_pop", "ScalePulse", "utopia_in", "char_drip"].indexOf(kind);
            if (op < 0 || pose.length !== 8 || pivot.length !== 2 || outer.length !== 6 || inner.length !== 6 ||
                (basis && basis.length !== 6)) throw new RangeError("invalid glyph motion bounds");
            const fields = Float64Array.from([...pose, ...(basis ?? [1, 0, 0, 1, 0, 0]), ...outer, ...inner, ...pivot, ...parameters]);
            const data = compileBytes(new Uint8Array(fields.buffer), (ptr, len, out) =>
                core.kara_glyph_envelope(op | (basis ? 0 : 256), ptr, len / 8, out));
            const values = new Float64Array(data.buffer, 8, (data.length - 16) / 8);
            return Array.from({length: values.length / 6}, (_, i) => values.subarray(i*6, i*6+6));
        },

        measurePolyline(points) {
            const xy = pointBytes(points);
            const data = polyline(xy, 0);
            const measured = new Float64Array(data.buffer);
            const distances = Array.from({length: measured.length / 3}, (_, i) => measured[3*i+2]);
            return {
                distances, length: distances.at(-1), signedArea: new Float64Array(polyline(xy, 5).buffer)[0],
                point: progress => pointsOf(polyline(data, 1, progress))[0],
                prefix(progress) {
                    if (!Number.isFinite(progress)) throw new RangeError("expected finite polyline progress");
                    return progress >= 1 ? pointsOf(xy) : pointsOf(polyline(data, 2, 0, Math.max(0, progress)));
                },
                slice: (start, end) => pointsOf(polyline(data, 3, start, end)),
                resample: count => pointsOf(polyline(data, 4, 0, 0, pointLimit(count))),
                stroke(width, maxPoints = 4096) {
                    const outline = pointsOf(polyline(xy, 6, width, 0, pointLimit(maxPoints)));
                    return outline.length ? [{start:outline[0],segments:outline.slice(1),closed:true}] : [];
                },
            };
        },
        pathDrawing(contours) {
            return new TextDecoder().decode(editPath(contours, new Uint8Array(), 0, 0, 0, 0));
        },
        resamplePath(contours, count, {tolerance = .25, maxPoints = 4096} = {}) {
            return readPath(editPath(contours, new Uint8Array(), 1, tolerance, pointLimit(count), pointLimit(maxPoints)));
        },
        morphPath(first, second, progress) {
            return readPath(editPath(first, pathBytes(second), 2, progress, 0, 0));
        },
        pathBoolean(first, second, operation = "intersection", {tolerance = .25, maxPoints = 4096, maxWork = 1000000} = {}) {
            const kind = ["intersection", "union", "difference", "xor"].indexOf(operation);
            if (kind < 0) throw new RangeError("unknown path boolean operation");
            if (!Number.isInteger(maxWork) || maxWork < 1 || maxWork > 0xffffffff) throw new RangeError("invalid work budget");
            return readPath(editPath(first, pathBytes(second), 4 + kind, tolerance, maxWork, pointLimit(maxPoints)));
        },
        intersectConvex(contours, boundary, {tolerance = .25, maxPoints = 4096} = {}) {
            return readPath(editPath(contours, pointBytes(boundary), 3, tolerance, 0, pointLimit(maxPoints)));
        },

        packPath: pathBytes,
        prepareLyricTargets,
        prepareScanlineRow,
        createVectorShapes,
        prepareSceneBranch,
        joinSceneBranches,
        resolveParameter(value, context) {
            const bytes = new TextEncoder().encode(JSON.stringify({value, context}, sceneValue));
            return JSON.parse(responseText(compileBytes(bytes, core.kara_parameter)));
        },
        worldBreakpoints(nodes, window) {
            const bytes = new TextEncoder().encode(JSON.stringify({nodes, window}, sceneValue));
            return JSON.parse(responseText(compileBytes(bytes, core.kara_world_breakpoints)));
        },
        planTimingHighlights({cells = [], ...row}) {
            const geometry = measuredTextCells(cells);
            const data = new TextEncoder().encode(JSON.stringify(row, sceneValue));
            return withBytes(geometry.byteLength, ptr => {
                new Float64Array(core.memory.buffer, ptr, geometry.length).set(geometry);
                return JSON.parse(responseText(compileBytes(data, (src, n, out) =>
                    core.kara_timing_highlights(src, n, out, ptr, cells.length))));
            });
        },

        planHighlightPaint(layers, {tilt = 0, scale = 1, blendGlow = false, stack} = {}) {
            const bytes = new TextEncoder().encode(JSON.stringify({layers, tilt, scale, blendGlow, stack}, sceneValue));
            return JSON.parse(responseText(compileBytes(bytes, core.kara_highlight_paint)));
        },

        highlightRegions(layers, {mode = "union", project} = {}) {
            const bytes = new TextEncoder().encode(JSON.stringify({mode, layers, project}, sceneValue));
            const coverage = JSON.parse(responseText(compileBytes(bytes, core.kara_highlight_regions)));
            return project ? coverage.local : coverage.strips;
        },
        lyricRuleClocks(targets, {anchor = "timing", stagger = 0, source} = {}) {
            const bytes = new TextEncoder().encode(JSON.stringify({anchor, stagger, source, targets}, sceneValue));
            return JSON.parse(responseText(compileBytes(bytes, core.kara_rule_clocks))).map(
                ([index, interval, noteDuration, staggerOffset]) => ({index, interval, noteDuration, staggerOffset}));
        },

        pathBounds(contours) {
            return vectorPath(contours, 0, 0, 4096);
        },

        rasterFill(contours, {pixelBudget = 16 * 1024 * 1024} = {}) {
            if (!Number.isInteger(pixelBudget) || pixelBudget <= 0 || pixelBudget > 0xffffffff) {
                throw new RangeError("invalid raster pixel budget");
            }
            const [x, y, w, h] = vectorPath(contours, 0, 0, 4096);
            const left = Math.floor(x) - 2, top = Math.floor(y) - 2;
            const width = Math.ceil(x + w) + 2 - left, height = Math.ceil(y + h) + 2 - top;
            if (width * height > pixelBudget) throw new RangeError("glyph raster pixel budget exceeded");
            const result = compileBytes(pathBytes(contours), (ptr, len, out) =>
                core.kara_raster_fill(ptr, len, out, left, top, width, height, pixelBudget));
            if (result[0]) throw new RangeError(new TextDecoder().decode(result.subarray(1)));
            return {left, top, width, height, pixels: result.subarray(1)};
        },

        paintPath(contours, {border = 0, blur = 0, filled = true, cutout = false, shadow = false,
            solidBacking = false, keepFace = false, sweep, shaded = false, pixelBudget = 16 * 1024 * 1024} = {}) {
            if (!Number.isInteger(pixelBudget) || pixelBudget <= 0 || pixelBudget > 0xffffffff) {
                throw new RangeError("invalid raster pixel budget");
            }
            const flags = Number(filled) | Number(cutout) << 1 | Number(shadow) << 2 | Number(solidBacking) << 3 |
                Number(keepFace) << 4 | Number(sweep != null) << 5 | Number(shaded) << 6;
            const [dx, dy] = sweep ?? [0, 0];
            return readPlanes(compileBytes(pathBytes(contours), (ptr, len, out) =>
                core.kara_path_paint(ptr, len, out, border, blur, flags, dx, dy, pixelBudget)));
        },

        maskPlanes({width, height, pixels, left = 0, top = 0}, {stroke, sigma = 0, filled = true, cutout = false,
            shadow = false, solidBacking = false, keepFace = false, sweep, shaded = false} = {}) {
            const size = width * height;
            if (!Number.isInteger(width) || !Number.isInteger(height) || width <= 0 || height <= 0 ||
                !(pixels instanceof Uint8Array) || pixels.length !== size ||
                (stroke != null && (!(stroke instanceof Uint8Array) || stroke.length !== size))) {
                throw new RangeError("invalid coverage dimensions");
            }
            const flags = Number(filled) | Number(cutout) << 1 | Number(shadow) << 2 | Number(solidBacking) << 3 |
                Number(keepFace) << 4 | Number(sweep != null) << 5 | Number(shaded) << 6;
            const [dx, dy] = sweep ?? [0, 0];
            return withBytes(stroke ? size : 0, other => {
                if (stroke) new Uint8Array(core.memory.buffer, other, size).set(stroke);
                const output = compileBytes(pixels, (ptr, len, out) =>
                    core.kara_mask_planes(ptr, stroke ? other : 0, len, width, height, sigma, flags, dx, dy, out));
                return readPlanes(output, left, top);
            });
        },

        flattenContour(contour, {tolerance = .25, maxPoints = 4096} = {}) {
            return vectorPath([contour], 1, tolerance, maxPoints);
        },

        contourGrid(contours, padding) {
            const data = vectorPath(contours, 2, padding, 4096);
            return {bounds: data.subarray(0, 4), records: data.subarray(4)};
        },

        // Project mask rectangles (x, y, width, height) through the poses that
        // bound a draw. Particle motion instead carries its three transforms,
        // peak scale and [minX, minY, maxX, maxY] trajectory offsets.
        coverDrawPlanes(cols, rows, planes, {
            tileSize = 64, poses = [[1, 0, 0, 1, 0, 0]], extraPadding = 0,
            particle, unbounded = false,
        } = {}) {
            const mode = unbounded ? 0 : particle ? 2 : 1;
            const size = mode === 2 ? 184 : mode === 1 ? 12 + 48 * poses.length : 0;
            const input = new Uint8Array(16 + size + 44 * planes.length);
            const view = new DataView(input.buffer);
            let offset = 0;
            function word(value) {
                if (!Number.isInteger(value) || value < 0 || value > 0xffffffff) {
                    throw new RangeError("invalid coverage grid");
                }
                view.setUint32(offset, value, true);
                offset += 4;
            }
            function real(value) {
                if (!Number.isFinite(value)) throw new RangeError("invalid coverage geometry");
                view.setFloat64(offset, value, true);
                offset += 8;
            }
            function numbers(fields, n) {
                if (fields.length !== n) throw new RangeError("invalid coverage geometry");
                fields.forEach(real);
            }
            [cols, rows, tileSize, mode].forEach(word);
            if (mode === 1) {
                word(poses.length);
                poses.forEach(p => numbers(p, 6));
                real(extraPadding);
            } else if (mode === 2) {
                [particle.outer, particle.base, particle.inner].forEach(p => numbers(p, 6));
                real(particle.peakScale);
                numbers(particle.offsetBounds, 4);
            }
            for (const {alternate = false, bounds, padding = 0} of planes) {
                word(Number(alternate));
                numbers(bounds, 4);
                real(padding);
            }
            const output = compileBytes(input, core.kara_plane_coverage);
            const rects = new Uint32Array(output.buffer, 8);
            return planes.map((_, i) => ({alternate: Boolean(rects[5*i]),
                bounds: [...rects.subarray(5*i + 1, 5*i + 5)]}));
        },

        // Bounds are half-open tile coordinates. Commands keep both mask variants
        // in painter order. The tile triples can be shared across animation spans.
        batchDrawPlanes(cols, rows, planes) {
            const input = new Uint8Array(8 + planes.length * 20);
            const view = new DataView(input.buffer);
            function word(index, value) {
                if (!Number.isInteger(value) || value < 0 || value > 0xffffffff) {
                    throw new RangeError("invalid tile coordinate");
                }
                view.setUint32(index * 4, value, true);
            }
            word(0, cols);
            word(1, rows);
            planes.forEach(({alternate = false, bounds}, i) => {
                if (bounds.length !== 4) throw new RangeError("expected four tile coordinates");
                word(2 + i * 5, Number(alternate));
                bounds.forEach((value, j) => word(3 + i * 5 + j, value));
            });
            const output = compileBytes(input, (ptr, len, size) => core.kara_draw_batches(ptr, len, size, 0));
            const fields = new Uint32Array(output.buffer);
            const commands = [];
            let cursor = 1;
            for (let i = 0; i < fields[0]; i++) {
                const n = fields[cursor++], m = fields[cursor++];
                commands.push({primary: fields.subarray(cursor, cursor + n),
                    alternate: fields.subarray(cursor + n, cursor + n + m)});
                cursor += n + m;
            }
            return {commands, tiles: output.subarray(cursor * 4), packed: output};
        },

        bindDrawSpans(spans) {
            const length = spans.reduce((n, s) => n + 28 + 4 * s.addresses.length + s.layout.tiles.length, 0);
            const input = new Uint8Array(length);
            const view = new DataView(input.buffer);
            let cursor = 0;
            for (const {first, stop, order, layout, addresses} of spans) {
                if (addresses.length !== layout.commands.length || layout.tiles.length % 12) {
                    throw new RangeError("invalid draw span");
                }
                view.setUint32(cursor, addresses.length, true);
                cursor += 4;
                for (const address of addresses) {
                    if (!Number.isInteger(address) || address < 0 || address > 0x7fffffff) {
                        throw new RangeError("invalid draw address");
                    }
                    view.setUint32(cursor, address, true);
                    cursor += 4;
                }
                view.setFloat64(cursor, first, true);
                view.setFloat64(cursor + 8, stop, true);
                view.setInt32(cursor + 16, order, true);
                view.setUint32(cursor + 20, layout.tiles.length / 12, true);
                cursor += 24;
                input.set(layout.tiles, cursor);
                cursor += layout.tiles.length;
            }
            return compileBytes(input, (ptr, len, size) => core.kara_draw_batches(ptr, len, size, 1));
        },

        // build(add) can refer to earlier addresses while generating a group.
        // Tags at each scalar are 0 for plain values, or 1..5 for positive and
        // negative addresses, atlas coordinates, paint cases and motion cases.
        buildRecords(base, build) {
            if (!Number.isInteger(base) || base < 0 || base > 2048 * 8192 * 4) {
                throw new RangeError("invalid record base");
            }
            let handle = core.kara_records_new(base);
            try {
                const add = (values, {tags = [], material = false} = {}) => {
                    if (!handle) throw new TypeError("record builder has finished");
                    if (tags.length && tags.length !== values.length) throw new RangeError("invalid record tags");
                    return withBytes(values.length * 4 + tags.length, ptr => {
                        new Float32Array(core.memory.buffer, ptr, values.length).set(values);
                        const kinds = ptr + values.length * 4;
                        new Uint8Array(core.memory.buffer, kinds, tags.length).set(tags);
                        const address = core.kara_records_add(handle, ptr, values.length, kinds,
                            Number(tags.length > 0), Number(material));
                        if (address < 0) throw new RangeError("invalid Hook record or texture capacity");
                        return address;
                    });
                };
                // Three scalar addresses per coverage plane identify geometry,
                // paint and band. State holds transform, clip, opacity, motion,
                // clip motion, inherited masks, sweep projection, mode and face opacity.
                const drawSpan = ({layout, planes, state, alternate = false, local = false,
                    first, stop, order}) => {
                    if (!handle) throw new TypeError("record builder has finished");
                    if (state.length !== 9 || planes.some(p => p.length !== 3)) {
                        throw new RangeError("invalid draw state or plane record");
                    }
                    const words = Float32Array.from([...state, ...planes.flatMap(p => [...p])]);
                    const flag = Number(local) | (Number(alternate) << 1);
                    const output = withBytes(words.byteLength, ptr => {
                        new Float32Array(core.memory.buffer, ptr, words.length).set(words);
                        return compileBytes(layout.packed, (grid, n, size) =>
                            core.kara_command_records(handle, grid, n, ptr, words.byteLength, flag, size));
                    });
                    if (output[0] === 255) throw new RangeError(new TextDecoder().decode(output.subarray(1)));
                    const bytes = new Uint8Array(23 + output.length);
                    const header = new DataView(bytes.buffer);
                    header.setFloat64(0, first, true);
                    header.setFloat64(8, stop, true);
                    header.setInt32(16, order, true);
                    header.setUint32(20, (output.length - 1) / 12, true);
                    bytes.set(output.subarray(1), 24);
                    return {bytes, batched: Boolean(output[0])};
                };
                const paint = ({color = 0xffffff00, kind = 0, opacity = 1, stops = -1, feather = -1,
                    custom = -1, material = -1, screen = false, vertical = false, materials = false, local = false} = {}) => {
                    if (!handle) throw new TypeError("record builder has finished");
                    if (!Number.isInteger(color) || color < 0 || color > 0xffffffff ||
                        !Number.isInteger(kind) || kind < 0 || kind > 5 || !Number.isFinite(opacity) ||
                        opacity < 0 || opacity > 1) throw new RangeError("invalid paint color, kind or opacity");
                    return withBytes(16, ptr => {
                        new Int32Array(core.memory.buffer, ptr, 4).set([stops, feather, custom, material]);
                        const flags = Number(screen) | Number(vertical) << 1 | Number(materials) << 2 | Number(local) << 3;
                        const address = core.kara_plane_paint(handle, color, kind, opacity, ptr, flags);
                        if (address < 0) throw new RangeError("Hook data texture is full");
                        return address;
                    });
                };
                const resolvedDraws = input => {
                    if (!handle) throw new TypeError("record builder has finished");
                    const output = compileBytes(input, (ptr, n, out) => core.kara_resolved_draws(handle, ptr, n, 0, out));
                    if (output[0] === 255) throw new RangeError(new TextDecoder().decode(output.subarray(1)));
                    return {bytes: output.subarray(1), batched: Boolean(output[0])};
                };
                const result = build(add, drawSpan, paint, resolvedDraws);
                if (result?.then) throw new TypeError("record builder must be synchronous");
                function section(index, Type) {
                    return withBytes(4, n => {
                        const ptr = core.kara_records_section(handle, index, n) >>> 0;
                        const count = new DataView(core.memory.buffer).getUint32(n, true);
                        return new Type(core.memory.buffer, ptr, count).slice();
                    });
                }
                const sites = ["address", "negativeAddress", "mask", "paint", "motion", "material"]
                    .map((key, i) => [key, section(i + 1, Uint32Array)]);
                return {values: section(0, Float32Array), sites: Object.fromEntries(sites), result};
            } finally {
                core.kara_records_free(handle);
                handle = 0;
            }
        },

        // Relocate one worker's float texture into a linked texture. Each patch
        // has a type, u32 site offsets, and (for masks or cases) a lookup table.
        relocateRecords(values, base, patches) {
            if (!(values instanceof Float32Array) || !Number.isInteger(base) || base < 0 || base >= 2 ** 24) {
                throw new RangeError("invalid record texture or base");
            }
            const kinds = ["address", "negativeAddress", "mask", "case"];
            return withBytes(values.byteLength, data => {
                new Float32Array(core.memory.buffer, data, values.length).set(values);
                for (const {type, sites, mapping = []} of patches) {
                    const kind = kinds.indexOf(type);
                    if (kind < 0) throw new RangeError("invalid relocation type");
                    withBytes(4 * (sites.length + mapping.length), ptr => {
                        const lookup = ptr + sites.length * 4;
                        new Uint32Array(core.memory.buffer, ptr, sites.length).set(sites);
                        new Uint32Array(core.memory.buffer, lookup, mapping.length).set(mapping);
                        if (core.kara_relocate(data, values.length, ptr, sites.length, lookup, mapping.length,
                            base, kind)) throw new RangeError("invalid Hook record relocation");
                    });
                }
                return new Float32Array(core.memory.buffer, data, values.length).slice();
            });
        },

        // Input is a little-endian packed stream: u32 width, height, tileSize,
        // base, maxTile; i64 frameBudget; f64 start, stop; followed by
        // (i32 relocation, u32 length, span bytes) groups. Span records contain
        // f64 start/end, i32 order, u32 draw count and i32 tile/record/planes triples.
        hookTileIndex(input) {
            if (!(input instanceof Uint8Array)) throw new TypeError("expected packed tile spans");
            const output = compileBytes(input, core.kara_hook_index);
            return decodeIndex(output);
        },

        parseAss(text) {
            const output = compileBytes(new TextEncoder().encode(text), core.kara_ass_document);
            return JSON.parse(responseText(output));
        },

        readLyricSources(source, options = {}) {
            const ass = typeof source === "string" ? source : writeDocument({operation:"serialize", records:source.records, newline:true});
            const input = new TextEncoder().encode(JSON.stringify({...options, ass}));
            return JSON.parse(responseText(compileBytes(input, core.kara_lyric_sources)));
        },
        parseDocument,
        planEventInsertion({records}) {
            return JSON.parse(writeDocument({operation:"eventInsertion", records:[],
                raw:records.map(r=>typeof r === "string" ? r : null)}));
        },
        peakActiveEvents(intervals) {
            return Number(writeDocument({operation:"peakEvents", records:[], intervals}));
        },
        serializeDocument({records}) {
            return writeDocument({operation: "serialize", records, newline: true});
        },
        createDocument({width = 1280, height = 720, styles = []} = {}) {
            if (![width, height].every(v => typeof v === "bigint" || Number.isSafeInteger(v))) {
                throw new RangeError("document dimensions must be positive integers");
            }
            const records = styles.map(style => ({...style, kind: "style"}));
            return parseDocument(writeDocument({operation: "create", dimensions: [String(width), String(height)], records}));
        },

        formatAssTime(milliseconds) {
            if (typeof milliseconds !== "bigint") {
                if (!Number.isFinite(milliseconds)) throw new RangeError("invalid timestamp");
                milliseconds = BigInt(Math.trunc(milliseconds));
            }
            const input = new TextEncoder().encode(milliseconds.toString());
            return responseText(compileBytes(input, (ptr, len, out) => core.kara_ass_clock(ptr, len, out, 1)));
        },

        // Keep a font face open while compiling multiple lines. An uncovered
        // character returns null so the host can supply its chosen fallback.
        openFont(source, index = 0) {
            if (!(source instanceof Uint8Array) || !Number.isInteger(index) || index < 0 || index > 0xffffffff) {
                throw new TypeError("expected OpenType bytes and a face index");
            }
            const words = Math.ceil(source.length / 8);
            const data = core.kara_alloc(words) >>> 0;
            new Uint8Array(core.memory.buffer, data, source.length).set(source);
            const handle = core.kara_font_new(data, source.length, index) >>> 0;
            if (!handle) {
                core.kara_free(data, words);
                throw new RangeError("invalid or unsupported OpenType face");
            }
            const resource = {handle, data, words};
            let closed = false;
            function shape(text, {size, scaleX = 100, scaleY = 100, spacing = 0, outline = 0,
                palt = false, contours = true, italic = false, bold = false, fallbacks = [], alignment = 7, maxPoints = 4096} = {}, clusters = false, path = false) {
                if (closed) throw new TypeError("font is closed");
                const handles = [handle, ...fallbacks.map(face => {
                    const id = fontHandles.get(face);
                    if (!id) throw new TypeError("fallback must be an open face from this engine");
                    return id;
                })];
                return withBytes(48 + handles.length * 4, args => {
                    new Uint32Array(core.memory.buffer, args + 48, handles.length).set(handles);
                    new Float64Array(core.memory.buffer, args, 6).set([size, scaleX, scaleY, spacing, 0, outline]);
                    const flags = Number(palt) | 2 | Number(contours) << 2 | Number(italic) << 3 | Number(bold) << 6;
                    if (path) {
                        if (!Number.isInteger(alignment) || alignment < 1 || alignment > 9 ||
                            !Number.isInteger(maxPoints) || maxPoints < 1 || maxPoints > 0xffffffff) {
                            throw new RangeError("invalid alignment or outline point budget");
                        }
                        const literal = new TextEncoder().encode(text.replaceAll("\\", "\\\u2060"));
                        const data = responseBytes(compileBytes(literal, (ptr, len, out) =>
                            core.kara_font_text_path(args + 48, handles.length, ptr, len, args, flags, alignment, maxPoints, out)));
                        if (!data.length) return null;
                        const view = new DataView(data.buffer, data.byteOffset, data.length);
                        const n = view.getUint32(32, true);
                        return {bounds:Array.from({length:4}, (_, i) => view.getFloat64(8*i, true)),
                            faces:Array.from({length:n}, (_, i) => ({index:view.getUint32(36+12*i, true),
                                emRatio:view.getFloat64(40+12*i, true)})),
                            contours:readPath(data.subarray(36+12*n))};
                    }
                    const bytes = compileBytes(new TextEncoder().encode(text), (ptr, len, out) =>
                        core.kara_font_layout(args + 48, handles.length, 0, 0, ptr, len, args, flags | 16 | Number(clusters) << 5, out));
                    return JSON.parse(responseText(bytes));
                });
            }
            function sourceLayout(source, {fallbacks = [], rubyFonts = [], track, ...layout}, mode, output) {
                if (closed) throw new TypeError("font is closed");
                const handles = [handle, ...[...fallbacks, ...rubyFonts].map(f => {
                    const id = fontHandles.get(f);
                    if (!id) throw new TypeError("expected an open font from this engine");
                    return id;
                })];
                let input;
                if (mode !== "event") {
                    input = {...track, source, layout, output};
                } else {
                    if (![source.start_time, source.end_time].every(Number.isSafeInteger)) {
                        throw new RangeError("event timestamps must be safe integer milliseconds");
                    }
                    input = {...layout, text: source.text, start: source.start_time/1000, end: source.end_time/1000};
                }
                const data = new TextEncoder().encode(JSON.stringify(input, sceneValue));
                const compile = {event: core.kara_layout_ass_event, track: core.kara_layout_ass_track,
                    hook: core.kara_export_ass_track}[mode];
                return withBytes(handles.length * 4, ptr => {
                    new Uint32Array(core.memory.buffer, ptr, handles.length).set(handles);
                    const bytes = compileBytes(data, (src, len, out) =>
                        compile(src, len, out, ptr, handles.length, 1 + fallbacks.length));
                    return mode === "hook" ? hookBytes(bytes) : JSON.parse(responseText(bytes));
                });
            }
            const font = {
                missingCodePoints(text) {
                    if (closed) throw new TypeError("font is closed");
                    return JSON.parse(responseText(compileBytes(new TextEncoder().encode(text),
                        (ptr, len, out) => core.kara_font_missing(handle, ptr, len, out))));
                },
                shape(text, options) { return shape(text, options); },
                layoutAssEvent(event, options) { return sourceLayout(event, options, "event"); },
                layoutAssTrack(source, options) { return sourceLayout(source, options, "track"); },
                exportAssTrack(source, options, output = {}) { return sourceLayout(source, options, "hook", output); },
                layoutTrack(song, options) { return sourceLayout(song, options, "track"); },
                exportTrack(song, options, output = {}) { return sourceLayout(song, options, "hook", output); },
                outlineText(text, options) { return shape(text, options, false, true); },
                shapeClusters(text, options) { return shape(text, options, true); },
                close() {
                    if (closed) return;
                    closed = true;
                    fontHandles.delete(font);
                    fontResources.unregister(font);
                    releaseFont(resource);
                },
            };
            fontHandles.set(font, handle);
            fontResources.register(font, resource, font);
            return font;
        },

        readAssText(text, {softBreak = " ", record = 0, style = "Default",
            styles = [style], lyricsOnly = false} = {}) {
            const input = new TextEncoder().encode(JSON.stringify([text, softBreak, record,
                lyricsOnly ? "Default" : style, styles, lyricsOnly]));
            const event = JSON.parse(responseText(compileBytes(input, core.kara_bind_ass_text)));
            return {...event, text: event.runs.map(r => r[0]).join(""),
                timing: event.timing.map(([offset, kind, seconds]) => ({offset, kind, seconds})),
                cues: event.cues.map(([id, preset, offset, placement]) => ({id, preset, offset, placement}))};
        },

        // Offsets count Unicode code points. Each segment references its source
        // tag, absolute time interval, and optional reading slice and layout mode.
        projectLyrics(text, tags, {start = 0, record = null, cues = [], rubyLayout = true} = {}) {
            const args = [text, tags.map(t => [t.offset, t.seconds]), cues.map(c => [c.id, c.offset]),
                record, start, rubyLayout];
            const input = new TextEncoder().encode(JSON.stringify(args));
            return JSON.parse(responseText(compileBytes(input,
                (ptr, len, out) => core.kara_project_lyrics(ptr, len, out, 0))));
        },

        assTokens(text, softBreak = " ", record = 0) {
            return JSON.parse(responseText(compileBytes(encodeStrings([text, softBreak]),
                (ptr, len, size) => core.kara_ass_tokens(record, ptr, len, size))));
        },

        translateWgsl(module, namespace, entry = "kara_compile_paint") {
            const output = compileBytes(encodeStrings([module, namespace, entry]), core.kara_translate);
            return responseText(output);
        },

        // Built-in motion program bodies use the same packed parameters as the
        // native compiler. Tween bits select position, scale, skew, rotation,
        // opacity, border, fill and outline. Transform bits select local and zoom.
        motionProgram(motion) {
            const input = new TextEncoder().encode(JSON.stringify(motion, sceneValue));
            return JSON.parse(responseText(compileBytes(input, core.kara_authored_motion)));
        },

        motionShader(kind, options = 0) {
            return new TextDecoder().decode(compileBytes(new TextEncoder().encode(kind),
                (ptr, len, size) => core.kara_motion_shader(ptr, len, size, options)));
        },

        assembleShader({features = 0, sourceFps = 0, motion = "", materials = "", sweep = "",
            motionCases = "", paintCases = ""} = {}) {
            const input = encodeStrings([motion, materials, sweep, motionCases, paintCases]);
            return new TextDecoder().decode(compileBytes(input,
                (ptr, len, size) => core.kara_shader(features, sourceFps, ptr, len, size)));
        },

        packMasks(masks) {
            const atlas = core.kara_atlas_new();
            try {
                const locations = masks.map(({width, height, pixels}) => {
                    if (!Number.isInteger(width) || !Number.isInteger(height)
                        || !(pixels instanceof Uint8Array) || width * height !== pixels.length) {
                        throw new RangeError("invalid coverage mask");
                    }
                    const address = withBytes(pixels.length, ptr => {
                        new Uint8Array(core.memory.buffer, ptr, pixels.length).set(pixels);
                        return core.kara_atlas_add(atlas, width, height, ptr, pixels.length);
                    });
                    if (address < 0) throw new RangeError("mask exceeds atlas dimensions");
                    return [address % 2048, Math.floor(address / 2048)];
                });
                const pixels = withBytes(4, len => {
                    const ptr = core.kara_atlas_pixels(atlas, len) >>> 0;
                    const size = new DataView(core.memory.buffer).getUint32(len, true);
                    return new Uint8Array(core.memory.buffer, ptr, size).slice();
                });
                return {locations, pixels};
            } finally {
                core.kara_atlas_free(atlas);
            }
        },

        // A host can also supply already sampled poses and painted masks. Draws
        // retain array painter order. Color is RRGGBBAA with ASS inverted alpha.
        layoutTracks(tracks, fonts) {
            const data = new TextEncoder().encode(JSON.stringify(tracks, sceneValue));
            return JSON.parse(responseText(compileWithFonts(data, fonts, core.kara_layout_tracks)));
        },

        composeSceneFragments,
        planSceneFragments,

        exportDraws(scene, fonts = []) {
            return scene instanceof Uint8Array ? finishScene(transferableScene(scene), fonts, "hook") : compileDraws(scene);
        },

        unpackMotionLayers(data, named = []) {
            if (!(data instanceof Uint8Array) || !Array.isArray(named)) throw new TypeError("invalid motion layer table");
            const header = new TextEncoder().encode(JSON.stringify(named, sceneValue));
            const input = new Uint8Array(4 + header.length + data.length);
            new DataView(input.buffer).setUint32(0, header.length, true);
            input.set(header, 4);
            input.set(data, 4 + header.length);
            return JSON.parse(responseText(compileBytes(input, core.kara_describe_motion_layers)));
        },

        prepareDraws(scene, fonts = []) {
            return scene instanceof Uint8Array ? finishScene(transferableScene(scene), fonts, "prepare") : compileDraws(scene, "prepare");
        },

        prepareSceneJson(bytes, fonts = []) {
            if (!(bytes instanceof Uint8Array)) throw new TypeError("expected UTF-8 scene bytes");
            return exportScene(bytes, fonts, [], 0, "prepare");
        },

        // Compile UTF-8 JSON directly, including scenes saved by Python's Scene.to_portable.
        exportSceneJson(bytes, fonts = []) {
            if (!(bytes instanceof Uint8Array)) throw new TypeError("expected UTF-8 scene bytes");
            return exportScene(bytes, fonts, [], 0);
        },

        // Get the fragment shader and row-aligned textures for direct GPU upload.
        sceneResources(scene, fonts = []) {
            return unpackResources(scene instanceof Uint8Array ? finishScene(transferableScene(scene), fonts, "resources") : compileDraws(scene, "resources"));
        },

        sceneResourcesJson(bytes, fonts = []) {
            if (!(bytes instanceof Uint8Array)) throw new TypeError("expected UTF-8 scene bytes");
            return unpackResources(exportScene(bytes, fonts, [], 0, "resources"));
        },

        // Link resolved spans to their timeline directory and package the two textures.
        // Record addresses start at seven, after the renderer's scene header.
        finishHook({width, height, start = 0, end, records, spans, mask, shader = {}, parameters = "", maxBytes = Infinity}) {
            if (![width, height].every(v => Number.isInteger(v) && v > 0 && v <= 0xffffffff) ||
                !(records instanceof Float32Array) || !(mask instanceof Uint8Array) ||
                !spans.every(s => s.bytes instanceof Uint8Array)) throw new TypeError("invalid scene resources");
            const groups = new Uint8Array(spans.reduce((n, span) => n + 8 + span.bytes.length, 0));
            const view = new DataView(groups.buffer);
            let cursor = 0;
            for (const {bytes, relocation = 0} of spans) {
                view.setInt32(cursor, relocation, true);
                view.setUint32(cursor + 4, bytes.length, true);
                groups.set(bytes, cursor + 8);
                cursor += 8 + bytes.length;
            }
            const offset = 7 + records.length;
            const index = decodeIndex(compileBytes(groups, (ptr, len, out) =>
                core.kara_scene_index(ptr, len, out, width, height, offset, start, end)));
            if (index.error) {
                const error = new RangeError("Hook GPU work budget exceeded");
                Object.assign(error, index.error);
                throw error;
            }
            const data = new Uint8Array(offset * 4 + index.records.length);
            const values = new Float32Array(data.buffer);
            values.set([1, start, end, width, height, Math.ceil(width / 64), index.root]);
            values.set(records, 7);
            data.set(index.records, offset * 4);
            const features = (shader.features ?? 0) | (spans.some(s => s.batched) ? 128 : 0);
            return this.encodeHook(mask, data, parameters + this.assembleShader({...shader, features}), maxBytes);
        },

        // Pack standalone libplacebo Hook bytes from the lowered textures
        // and assembled source (including any material parameter declarations).
        encodeHook(mask, data, shader, maxBytes = Infinity) {
            if (!(mask instanceof Uint8Array) || !(data instanceof Uint8Array) || typeof shader !== "string") {
                throw new TypeError("expected texture bytes and shader source");
            }
            const source = new TextEncoder().encode(shader);
            const m = mask.length, d = data.length, s = source.length;
            const size = core.kara_encode_hook(0, m, 0, d, 0, s, 0, 0) >>> 0;
            if (!size || size > maxBytes) throw new RangeError("Hook exceeds texture or byte budget");
            return withBytes(m + d + s + size, ptr => {
                const bytes = new Uint8Array(core.memory.buffer);
                bytes.set(mask, ptr);
                bytes.set(data, ptr + m);
                bytes.set(source, ptr + m + d);
                const out = ptr + m + d + s;
                if (core.kara_encode_hook(ptr, m, ptr + m, d, ptr + m + d, s, out, size) !== size) {
                    throw new RangeError("invalid Hook buffer size");
                }
                return new Uint8Array(core.memory.buffer, out, size).slice();
            });
        },

        // Shaped cell input: left, advance width, ink left/width/presence,
        // scaled em, scaled spacing, primary border, kind (0 space, 1 glyph,
        // 2 cluster). Output: left, width, pen shift, clearance, font advance.
        glyphCells(cells, {start = 0, spaceWidthPercent = 0, allowBiting = false,
            gap = -1, border = 0, secondary = 0, rtl = false} = {}) {
            return batch(cells, 9, 5, (src, dst, count) =>
                core.kara_glyph_cells(src, dst, count, start, spaceWidthPercent, allowBiting,
                    gap, border, secondary, rtl)).values;
        },

        // Records: slot counting from anchor edge, display start/end, extent.
        // Output distances are in script pixels and retain the input order.
        laneDistances(occupants, body, clearance) {
            return batch(occupants, 4, 1, (src, dst, count) =>
                core.kara_lane_distances(src, dst, count, body, clearance)).values;
        },
    };
}
