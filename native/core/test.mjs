// Run with: node native/core/test.mjs path/to/kara_core.wasm
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {createHash} from "node:crypto";
import {createLyricEngine} from "./wrapper.mjs";

const engine = await createLyricEngine(await WebAssembly.compile(await readFile(process.argv[2])));
{
    const passes=[["a","rim"],["b","rim"],["c",null],["a",null],
        [null,"intro"],["d","intro"],["b",null],["c",null]];
    const plan=engine.planSceneFragments(passes,{workers:3});
    assert.deepEqual(plan.groups.map(v => [...v]),[[4,5],[0,1,3,6],[2,7]]);
    assert.deepEqual([...plan.bandEnds],[2,2,3,4,6,6,7,8]);
    assert.deepEqual([...plan.positions(plan.groups[1],[0,2,2],{joins:[0]})],[0,3,3]);
    assert.equal(plan.positions(plan.groups[1],[0],{joins:[1]}),null);
    assert.equal(plan.positions([1,3,6],[0]),null);
    assert.equal(plan.positions([0,3,6],[0]),null);
    for(const [order,emitted,joins] of [[[2,1],[],[]],[[2],[1],[]],[[2],[0],[0]],[[2,7],[1,0],[]],[[8],[0],[]]]){
        assert.throws(()=>plan.positions(order,emitted,{joins}),/painter positions/);
    }
    assert.deepEqual(engine.planSceneFragments([],{workers:2}).groups.map(v=>[...v]),[[]]);
}
const stripKeys = (x0, x1) => [[0,[0,1,0,9]], [.25,[x0,1,x1,9]], [.25,[x0+2,3,x1+2,6]]];
const mergedStrips = engine.mergeColorStrips([stripKeys(10,20), stripKeys(0,10)]);
assert.deepEqual(mergedStrips, {order:[1,0], keys:[[0,[1,9,0,0,0]], [.25,[1,9,0,10,20]], [.25,[3,6,2,12,22]]]});
const stripBuffer = new Uint8Array(1 + 3 * 40);
stripBuffer.set(new Uint8Array(Float64Array.from(stripKeys(10,20).flat(2)).buffer), 1);
assert.deepEqual(engine.mergeColorStrips([stripBuffer.subarray(1), stripKeys(0,10)]), mergedStrips);
assert.equal(engine.mergeColorStrips([stripKeys(1,3),stripKeys(4,5)]), null);
assert.equal(engine.mergeColorStrips([stripKeys(0,1),[[0,[0,1,0,9]]]]), null);
assert.throws(() => engine.mergeColorStrips([stripKeys(2,1),stripKeys(0,2)]), /invalid color strip/);
const palette = [{color:0xfc100000,opacity:.4},{color:0x1644fc00,opacity:.8}];
const bandCanvas = {width:80,height:64,start:0,end:1,motionLayers:[
    {base:{position:[5,7]}}, {base:{scale:[2,1]}}, {base:{position:[1,2]}}],
    definitions:{bandPalettes:[palette],layerStacks:[[0,1]]}};
const bandDraw = {first:0,stop:1,planes:[{x:0,y:0,width:25,height:12,solid:true}]};
const bandHook = (paint, layers) => engine.exportDraws({...bandCanvas,draws:[
    {...bandDraw,band:{keys:mergedStrips.keys,...paint},...layers}]});
assert.deepEqual(bandHook({paletteRef:0},{layerStack:[0,2]}),bandHook({strips:palette},{layerRefs:[0,1,2]}));
assert.deepEqual(bandHook({paletteRef:0},{layerStack:[0]}),bandHook({strips:palette},{layerRefs:[0,1]}));
assert.throws(()=>bandHook({paletteRef:1},{}),/palette index/);
assert.throws(()=>bandHook({strips:palette,paletteRef:0},{}),/strips or paletteRef/);
assert.throws(()=>bandHook({strips:palette},{layerStack:[1]}),/stack index/);
assert.throws(()=>bandHook({strips:palette},{layerStack:[],layerRefs:[0]}),/either layerRefs or layerStack/);
const compactBase = [[7,9,-2,1.5,.25,-.5,19,.75,2],0x804020,0xee6655];
const namedBase = {position:[7,9],scale:[-2,1.5],skew:[.25,-.5],rotation:19,opacity:.75,border:2,
    fill:[128/255,64/255,32/255],outline:[238/255,102/255,85/255]};
const paintPose = layer => engine.exportDraws({...bandCanvas,definitions:{},motionLayers:[layer,{baseFrom:0}],
    draws:[{...bandDraw,layerRefs:[1]}]});
assert.deepEqual(paintPose({baseValues:compactBase}),paintPose({base:namedBase}));
assert.throws(()=>paintPose({baseValues:[compactBase[0],0x1000000,0]}),/24-bit RGB/);
assert.throws(()=>paintPose({base:namedBase,baseValues:compactBase}),/both base and baseValues/);
{
    const named = [{base:{opacity:.8}}];
    const data = new Uint8Array(2 * 88 + 12 + 24);
    const view = new DataView(data.buffer);
    const layer = (i, before, source, rgb) => {
        view.setUint32(i, before, true);
        view.setUint32(i+4, source, true);
        [1,2,1,1,0,0,0,1,0].forEach((v,j) => view.setFloat64(i+8+j*8,v,true));
        view.setUint32(i+80,rgb,true);
    };
    layer(0, 0, 0xfffffffe, 0xffffff);
    view.setFloat64(88, .125, true);
    view.setUint32(96, 1, true);
    view.setUint32(104, 2 << 8 | 1, true); // smooth, composed
    view.setFloat64(108, .25, true);
    view.setFloat64(116, .5, true);
    layer(124, 1, 0, 0xffffff);
    const expected = [{base:{position:[1,2]}, timeline:{origin:.125,clips:[
        {motionRef:0, at:.25, duration:.5, compose:true, curve:"smooth"}]}}, ...named, {baseFrom:0, callsFrom:0}];
    assert.deepEqual(engine.unpackMotionLayers(data,named), expected);
    const recipe = {...bandCanvas,definitions:{animations:[{type:"jump", height:8}]},
        draws:[{...bandDraw,layerRefs:[2]}]};
    assert.deepEqual(engine.exportDraws({...recipe,motionLayers:named,motionLayerData:data}),
        engine.exportDraws({...recipe,motionLayers:expected}));
    assert.throws(() => engine.unpackMotionLayers(data.subarray(0,123),named), /truncated|count/);
    assert.throws(() => engine.unpackMotionLayers(data), /position/);
}
const targetLine = {id:"vocal", parents:{word:"row", letter:"word", glow:"row", light:"glow"},
    targets:[{id:"row",role:"line"}, {id:"word",role:"syllable",aliases:["glow"],tags:["lead"]},
        {id:"first",nodeId:"word",role:"segment",tags:["lead"]},
        {id:"repeat",nodeId:"word",role:"segment",tags:["lead"]},
        {id:"letter",role:"character",tags:["lead"]}, {id:"light",role:"character"}]};
const catalog = engine.prepareLyricTargets(targetLine);
assert.deepEqual(catalog.query(), [0]);
assert.deepEqual(catalog.query({roles:["character","syllable"]}), [1]);
assert.deepEqual(catalog.query({tags:["lead"]}), [1,2,3]);
const [first, repeat] = targetLine.targets.slice(2,4);
assert.deepEqual(catalog.query({targets:[repeat,first,repeat]}), [3,2]);
assert.throws(() => catalog.query({targets:[{...first,nodeId:"letter"}]}), /does not belong/);
assert.throws(() => engine.prepareLyricTargets({...targetLine,parents:{a:"b",b:"a"}}), /cyclic/);
{
    const group = (id, parent) => ({id, parent, kind:"group", lifetime:[0,1]});
    const branch = engine.prepareSceneBranch([group("row"), group("word","row"), group("letter","word")]);
    const extra = engine.prepareSceneBranch([group("glow"), group("light","glow")]);
    const retained = engine.prepareLyricTargets({...targetLine, parents:{glow:"row"}}, [branch, extra]);
    const changed = engine.prepareLyricTargets({...targetLine, parents:{letter:"elsewhere"}}, [branch, extra]);
    const onlyBranch = engine.prepareLyricTargets({id:"vocal",targets:targetLine.targets}, [branch]);
    assert.throws(() => engine.prepareLyricTargets({...targetLine, parents:{row:"letter"}}, [branch]), /cyclic/);
    const numeric = engine.prepareSceneBranch([group(5)]);
    assert.throws(() => engine.prepareLyricTargets(targetLine,[numeric]), /named/);
    numeric.close();
    branch.close();
    extra.close();
    assert.throws(() => engine.prepareLyricTargets(targetLine,[branch]), /closed/);
    assert.deepEqual(onlyBranch.query(), [0,5]);
    assert.deepEqual(changed.query({roles:["syllable","character"]}), [1,4]);
    for (let mask = 0; mask < 128; mask++) {
        const roles = ["line","syllable","segment","character","ruby","cue","cue_icon"].filter((_,i) => mask & (1 << i));
        const expected = catalog.query({roles, targets:targetLine.targets});
        assert.deepEqual(retained.query({roles}), expected);
    }
    assert.deepEqual(retained.query({targets:[repeat,first,repeat]}), [3,2]);
    retained.close();
    changed.close();
    onlyBranch.close();
}
targetLine.parents.light = "other";
assert.deepEqual(catalog.query({roles:["character","syllable"]}), [1]);
assert.throws(() => catalog.query({get tags(){catalog.close();return []}}), /closed/);
catalog.close();
const relativeWidth = {field:"Glyph.font_size",steps:[["multiply",.25],["add",2],["clamp",0,10]]};
assert.equal(engine.resolveParameter(relativeWidth, {fontSize:16}), 6);
assert.equal(engine.resolveParameter(relativeWidth, {fontSize:64}), 10);
assert.equal(engine.resolveParameter({field:"Note.duration",steps:[["divide",2]]}, {noteDuration:.75}), .375);
assert.throws(() => engine.resolveParameter(relativeWidth, {canvasHeight:360}), /requires Glyph.font_size/);
assert.throws(() => engine.resolveParameter({field:"Canvas.height",steps:[["divide",0]]}, {canvasHeight:360}), /divisor/);
const ruleNotes = [{timing:[[1,1.25],[1.5,1.5],[1.25,1.5]],delay:.125}, {}];
assert.deepEqual(engine.lyricRuleClocks(ruleNotes, {anchor:"after_timing"}), [
    {index:0,interval:[1.625,1.625],noteDuration:0,staggerOffset:0}]);
assert.deepEqual(engine.lyricRuleClocks(ruleNotes, {source:{timing:[[2,2.5]],delay:-.25},stagger:.125}), [
    {index:0,interval:[1.75,2.25],noteDuration:.5,staggerOffset:0},
    {index:1,interval:[1.75,2.25],noteDuration:.5,staggerOffset:.125}]);
assert.deepEqual(engine.lyricRuleClocks(ruleNotes, {anchor:"exit",stagger:.125}), [
    {index:0,interval:null,noteDuration:null,staggerOffset:-.125},
    {index:1,interval:null,noteDuration:null,staggerOffset:0}]);
assert.throws(() => engine.lyricRuleClocks([{timing:[[2,1]]}]), /invalid lyric timing/);
const jumps = [[-.2,[0,1,0,4]], [.3,[0,1,8,4]], [.3,[2,1,2,4]], [.8,[4,1,6,4]]];
assert.deepEqual(engine.rectangleAt(jumps, .3), [2,1,2,4]);
assert.deepEqual(engine.rectangleAt(jumps, .3, {before:true}), [0,1,8,4]);
assert.deepEqual(engine.rectangleAt(jumps, .55), [3,1,4,4]);
assert.deepEqual(engine.rectangleAt(jumps, -1), jumps[0][1]);
assert.throws(() => engine.rectangleAt([...jumps,jumps[0]],0), /invalid rectangle/);
const assLabel = engine.assVisualText({text:{value:"A{B}\\N\nC", size:24}, state:{position:[20,-0.0000001],
    rotation:30, fill:[240,80,0], opacity:.5}, move:{to:[25,4], times:[10.5,101.5]},
    clip:{inverse:true,bounds:[.5,1.5,24.2,18.7]}});
assert.ok(assLabel.startsWith(String.raw`{\rDefault\q2\an7\fnDejaVu Sans\fe1\fs24`));
assert.ok(assLabel.includes(String.raw`\move(20,0,25,4,10,102)`));
assert.ok(assLabel.includes(String.raw`\1c&H0050F0&\2c&H0050F0&`));
assert.ok(assLabel.endsWith(String.raw`\iclip(0,2,24,19)}A\{B\}`+"\\\u2060N\\NC"));
const assFade = String.raw`\t(0,100,\1a&HFF&\2a&HFF&\3a&HFF&\4a&H80&)`;
assert.equal(engine.assTweenTag({times:[0,100],channels:["opacity"],target:{faceOpacity:0,shadowOpacity:.5},easeOut:true}), assFade+assFade);
const scaledEdge = t => [0,0,100*t*t,10];
const sections = engine.assClipSections([0,1],[.2,.73],scaledEdge);
assert(sections.length>2 && sections[0][0]<=.2 && sections.at(-1)[1]>=.73);
for (const [a,b] of sections) {
    for (const p of [0,.25,.5,.75,1]) {
        const mix=Math.round(100*a*a)*(1-p)+Math.round(100*b*b)*p;
        assert(Math.abs(100*(a+(b-a)*p)**2-mix)<=.75);
    }
}
const reset = (t,before) => [0,0,t<1 || (t===1 && before) ? t*20 : (t-1)*20,30];
assert.deepEqual(engine.assClipSections([0,1,2],[0,2],reset),[[0,1],[1,2]]);
assert.throws(()=>engine.assClipSections([0,1],[0,1],scaledEdge,{maxEvents:1}),/budget/);
assert.throws(()=>engine.assClipSections([0,.01],[0,.01],t=>[t*t*100000,0,5,5]),/resolution/);
const assPhases = {kind:"motion", phases:[[0,1,[0,0],[0,0],0]], smoother:false,budget:1};
assert.deepEqual(engine.planAssRectangle(assPhases),[[0,1]]);
const accelerated = {...assPhases,phases:[[0,.4,[10,-5],[.06,.06],0],[.4,1,[-10,5],[-.06,-.06],0]]};
assert.equal(engine.planAssRectangle(accelerated),null);
const assGrid = engine.planAssRectangle({...accelerated,budget:100});
assert(assGrid.length>2 && assGrid[0][0]===0 && assGrid.at(-1)[1]===1);
assert(assGrid.every(([a,b],i)=>a<b && (i===0 || a===assGrid[i-1][1])));
assert.deepEqual(engine.planAssRectangle({kind:"scale",smoother:true,knots:[[0,[1,1]],[1,[1.05,1.02]]]}),[6,-9,1,1,1]);
assert.equal(engine.planAssRectangle({kind:"scale",smoother:false,knots:[[0,[1,1]],[1,[1.75,1]]]}),null);
assert.throws(()=>engine.assVisualText({text:{value:"A",font:"a}b"}}), /text geometry/);
assert.ok(engine.assVisualText({text:{value:"A", encoding:"18446744073709551619"}}).includes("\\fe18446744073709551619"));
const cells = [{start: 0, end: 2, bounds: [1, 4, 10, 12], ink: [2.1, 5, 8.1, 10], border: 1},
    {start: 2, end: 3, bounds: [10, 4, 12, 12], ink: [11, 5, 9, 10], gap: 2}];
const grouped = engine.measureTextRanges({cells, length: 3, studio: true, ranges: [
    {start: 0, end: 3}, {start: 0, end: 2, glyph: cells[0]}], units: [[0, 2], [2, 3], [0, 1], [3, 3]]});
assert.deepEqual(grouped.bounds[0], [1, 4, 21, 12]);
assert.deepEqual(grouped.bounds[1], [1, 5, 11 * (7 / 11), 10]);
assert.deepEqual(grouped.owners, [0, 1]);
assert.deepEqual(grouped.units, [
    {split: false, indices: [0]}, {split: false, indices: [1]}, {split: true, indices: []}, {split: false, indices: []},
]);
assert.deepEqual(engine.measureTextRanges({cells: [cells[1], cells[0]], length: 3,
    units: [[0, 3], [1, 2], [3, 3]]}).units, [
    {split: false, indices: [0, 1]}, {split: true, indices: []}, {split: false, indices: []},
]);
assert.throws(() => engine.measureTextRanges({cells, length: 3, ranges: [{start: 1, end: 3}]}), /splits/);
const animatedCells = [{...cells[0], position:[4,4], layoutScale:[2,3]}, cells[1]];
const wordRange = engine.prepareTextRange({cells:animatedCells, length:3, start:0, end:3});
const poses = [[0,2,-1,0,10,7], [-1,0,.5,0,20,6]];
assert.deepEqual(wordRange.indices, [0,1]);
assert.deepEqual(wordRange.boundsAt(i => poses[i]), [6,4,20,10]);
animatedCells[0].bounds = [800,900,20,30];
assert.deepEqual(wordRange.boundsAt(i => poses[i]), [6,4,20,10]);
const finalCell = engine.prepareTextRange({cells, length:3, start:2, end:3});
assert.deepEqual(finalCell.boundsAt(i => { assert.equal(i,1); return [1,0,0,1,10,4]; }), cells[1].bounds);
assert.throws(() => wordRange.boundsAt(() => [1e308,0,0,1,0,0]), /nonfinite/);
assert.throws(() => engine.prepareTextRange({cells, length:3, start:1, end:2}), /splits/);
assert.throws(() => engine.prepareTextRange({cells, length:3, start:2, end:4}), /outside/);
assert.deepEqual(engine.planTrackWindow({source: [8, 10], timing: [8, 10]}), {
    base: [3, 11], display: [3, 11], reserved: null, entrance: 0, exit: 0,
});
assert.deepEqual(engine.planTrackWindow({source: [8, 10], timing: [8.25, 9.75], preview: 0, tail: 0,
    rules: [{at: "enter", duration: .25}], cues: [[7.5, 8]],
    scheduled: [{at: 10, duration: 2, flexible: true}, {at: "exit", duration: .5}],
    required: [[10.25, 10.5]], authored: [8, 12.5], flexibleEnd: 13}), {
    base: [8, 10], display: [7.5, 12.5], reserved: [7.5, 10.5], entrance: .25, exit: .5,
});
assert.throws(() => engine.planTrackWindow({source: [0, 1], timing: [0, 1],
    scheduled: [{at: "exit", duration: .25, offset: .1}]}), /cannot follow display end/);
const fixedVisuals = {source:[4,9], timing:[5,8], preview:0, tail:0, authored:[4,9],
    visuals:[{group:true, lifetime:[3,8]}, {parent:0, group:true, lifetime:[6,10]},
        {parent:1}, {parent:1, lifetime:[1,2]}, {group:true, lifetime:[0,1]},
        {lifetime:[4,9], clockStart:1, animations:[[.25,1]]}]};
assert.deepEqual(engine.planTrackWindow(fixedVisuals).reserved,[1.25,8]);
assert.deepEqual(engine.planTrackWindow({...fixedVisuals, visuals:fixedVisuals.visuals.slice(0,5)}).reserved,[6,8]);
assert.throws(()=>engine.planTrackWindow({...fixedVisuals, visuals:[{parent:0}]}), /earlier group/);
const handoff = {timing:[4,8],display:[3.75,8.5],entrance:1,exit:1};
assert.deepEqual(engine.fitTransitions(handoff),[.25,.5]);
assert.deepEqual(engine.fitTransitions({...handoff,adaptive:false}),[1,1]);
assert.deepEqual(engine.fitTransitions({...handoff,display:[4.25,7.9],entrance:0}),[1,0]);
const colors = [[-2, 0x0011ff], [0, 0x030200], [4, 0xfe3777]];
assert.deepEqual([-3,-1,0,4,8].map(x => engine.sampleColorRamp(colors,x)),
    [0x0011ff,0x020a80,0x030200,0xfe3777,0xfe3777]);
assert.throws(() => engine.sampleColorRamp(colors.toReversed(), 0), /ordered/);
const jumpKeys = [[-.4,-1],[.5,0],[.5,1],[.9,0],[2,1]];
const jumpFront = engine.sweepFront(jumpKeys, {time:.5,position:.5,end:1});
assert.equal(jumpFront.at,1);
assert.deepEqual(jumpFront.crossings,[[.5,1],[.7,-1]]);
assert.equal(jumpFront.keys[0][0],0);
assert.equal(jumpFront.keys.at(-1)[0],1);
assert.throws(()=>engine.sweepFront([[0,0],[0,1],[0,2]]),/at most two/);
assert.equal(engine.peakActiveEvents([[2n**80n,2n**80n+1n],[2n**80n+1n,2n**80n+3n],[-.5,.25],[0,.5]]),2);
assert.deepEqual(engine.planEventInsertion({records:["; banner","[Events]","Format: Start, Effect, Text",{}, "[Fonts]"]}),
    {section:1, format:null, end:4, columns:["Start","Effect","Text"]});
assert.throws(()=>engine.planEventInsertion({records:["[Events]","Format: Text, Effect"]}),/Text must be the final/);
const tempoCue = engine.planCueClock({trigger:6,bpm:120,steps:[0,.25,1]});
assert.deepEqual(tempoCue,{lead:2,duration:2,lifetime:[4,6],steps:[4,4.5,6]});
assert.deepEqual(engine.planCueClock({bpm:120,volume:[2,.5]}).duration,1);
assert.throws(() => engine.planCueClock({trigger:.1}), /lifetime/);
assert.throws(() => engine.planCueClock({steps:[0,1,1]}), /increase/);
const cueOptions = {bounds:[0,0,30,20],length:2,glyphs:[
    {start:0,end:1,bounds:[0,0,15,20],ink:[1,2,10,10]}, {start:1,end:2,bounds:[15,0,15,20]}],
    cues:[{offset:1,size:[6,8],gap:2}, {offset:0,size:[10,12],gap:3},
          {offset:2,size:[2,10],gap:0,position:[2,7]}],readings:[[0,2]]};
const placedCues = engine.layoutCues(cueOptions);
assert.deepEqual(placedCues.positions, [[28,6],[0,1],[2,7]]);
assert.deepEqual(placedCues.body, [[[13,0],[[1,1]]], [[21,0],[[1,1],[0,1]]]]);
assert.deepEqual(placedCues.readings, [[[17,0],[[1,1],[0,.5]]]]);
assert.deepEqual(engine.layoutCues({...cueOptions,vertical:true}).readings[0][0], [0,20]);
assert.deepEqual(engine.placeRowCues({bounds:[10,10,20,20],obstacles:[[10,9,20,30]],
    edges:[["above",[8,5],2], ["above",[10,4],3]]}), [[10,-5,20,35], [[10,2],[10,-5]]]);
assert.deepEqual(engine.cueReleases([1,3], [[.5,4,0],[1,3,0],[2,1,0],[3,9,9]]),
    [[0,.01,-7,0],[1,.01,-1,0]]);
assert.deepEqual(engine.planBarsCue({steps:[1,2,3],width:20,height:10,border:0,rightToLeft:true}),
    {size:[20,10],border:0,bars:[[0,0,4.5,10,3],[15.5,1.25,4.5,7.5,2]]});
const volume = engine.planVolumeCue({lifetime:[2,6],count:2,flashes:1,height:40,border:0,transition:0});
assert.deepEqual(volume.size,[20,40]);
assert.deepEqual(volume.flashes,[[.5,1,0,false]]);
assert.deepEqual(volume.columns.map(c=>c[4]),[4,5]);
const ornament = {kind:"note",size:16,em:36,box:[80,36],duration:1,seed:-13};
assert.deepEqual(engine.planParticle(ornament),engine.planParticle({...ornament,seed:4294967283}));
assert.equal(engine.planParticle({...ornament,kind:"ripple",index:7}),null);
assert.equal(engine.planParticle({...ornament,kind:"snow",entering:true}).parameters.length,13);
assert.throws(()=>engine.planParticle({...ornament,box:[-1,20]}),/particle size/);
const particleScene = {width:160,height:100,end:2,draws:[
    {group:{first:0.2,stop:0.9,draws:[{particle:{...ornament,position:[80,70],birth:0.05}}]}}]};
assert(engine.exportDraws(particleScene).length>1000);
assert.throws(()=>engine.exportDraws({...particleScene,draws:[{particle:{...ornament,birth:-1}}]}),/birth/);
const fall = engine.planParticle({...ornament,kind:"snow",entering:true});
assert.equal(engine.sampleGlyph(fall.effect, [0,0,1,1,0,0,0,1], 0, fall.parameters)[7],0);
const stars = {kind:"twinkle",duration:.8,size:5,box:[60,30],count:4,colors:[0xff400000,0x80ccff00]};
const burstHook = options => engine.exportDraws({width:160,height:100,end:2,draws:[{starBurst:options}]});
assert(burstHook(stars).length>1000);
assert.notEqual(Buffer.compare(burstHook(stars),burstHook({...stars,exiting:true})),0);
assert.throws(()=>burstHook({...stars,maxParticles:3}),/budget exceeded/);
const transitions = engine.planKaraokeTransitions({entry: "tilt_pop", exit: "spin_flip",
    timing: [1, 2], display: [0, 3], glyphs: [{host: 0}, {host: 1}, {reading: true, host: 0}]});
assert.deepEqual([transitions.entrance, transitions.exit], [.7, .6]);
assert.deepEqual(transitions.rules.map(r => [r.target, r.effect, r.at, r.offset]), [
    [0, "tilt_pop", "enter", 0], [1, "hide", "enter", 0], [1, "tilt_pop", "enter", .2],
    [2, "tilt_pop", "enter", 0], [0, "spin_flip", "exit", -.35], [1, "spin_flip", "exit", 0],
    [2, "spin_flip", "exit", -.35],
]);
const ornamentGlyphs = [{host:0}, {reading:true, host:0}, {host:1}, {host:2}, {reading:true, host:2}];
const ornamentOptions = {display:[1,4], entry:"stretch_in", entryDuration:.5, exit:"spin_flip",
    exitDuration:.427, stagger:.5, glyphs:ornamentGlyphs};
const ornaments = engine.planTransitionOrnaments(ornamentOptions);
assert.equal(ornaments.scaleBorder, true);
assert.deepEqual(ornaments.releases, [-2,-2,-1,0,0].map(i => 4-.427*.5+i*.107));
assert.deepEqual(ornaments.passes[0].clocks, [[1,.25],[1.125,.25],[1.25,.25]]);
assert.equal(ornaments.passes[0].copies.length, 5);
const independent = engine.planTransitionOrnaments({...ornamentOptions, entry:"glow_in", exitUnit:"character"});
assert.deepEqual(independent.releases, [-1,-1,-.5,0,0].map(i => 4-.427*.5+i*.427*.5));
assert.equal(independent.passes[0].copies.length, 28);
assert.deepEqual(engine.planTransitionOrnaments({display:[0,1], exit:"spin_flip", exitDuration:0}),
    {scaleBorder:false,releases:null,passes:[]});
assert.throws(() => engine.planTransitionOrnaments({...ornamentOptions, glyphs:[{reading:true,host:3}]}), /host/);
const resetMask = [[0,[0,0,15,5]], [.25,[2,0,13,5]], [.25,[4,1,12,6]], [1,[5,1,10,6]]];
const released = engine.releaseRectangles([{keys:resetMask, origin:3, times:[3.25]},
    {keys:resetMask, origin:5, times:[5.5,5.125]}]);
assert.deepEqual(released[0], engine.editRectangle(resetMask, {type:"release",time:.25}));
assert.deepEqual(released[1], engine.editRectangle(resetMask, {type:"release",time:.125}));
assert.deepEqual(engine.releaseRectangles([]), []);
assert.throws(() => engine.releaseRectangles([{keys:[],times:[1]}]), /invalid/);
{
    const [before, tint] = [Symbol(), {color:"gold"}];
    const inks = [{origin:3,keys:resetMask},{origin:3,keys:resetMask},{origin:3.125,keys:resetMask},{}];
    const changes = engine.planGlyphPaintEdits({inks, edits:[
        {release:[3.8,[0,1]]},{scale:[0,1,2,3]},{release:[3.25,[0,1,2,3]]},
        {tint:[before,[0,1]]},{clearTints:[1]},{tint:[tint,[0,1,1]]}
    ]});
    assert.deepEqual(changes.map(c=>c.index), [0,1,2,3]);
    assert.ok(changes.every(c=>c.scaleBorder));
    assert.equal(changes[0].keyData, changes[1].keyData);
    assert.deepEqual(changes[0].keyData, released[0]);
    assert.deepEqual(changes[2].keyData, engine.editRectangle(resetMask,{type:"release",time:.125}));
    assert.equal(changes[3].keyData,null);
    assert.deepEqual(changes[0].tints,[before,tint]);
    assert.deepEqual(changes[1].tints,[tint,tint]);
    assert.deepEqual(engine.planGlyphPaintEdits({inks,edits:[{tint:[before,[1]]},{clearTints:[1]}]}),[]);
    assert.throws(()=>engine.planGlyphPaintEdits({inks,edits:[{scale:[4]}]}), /slot/);
    const source = {lifetime:[3,4], keys:resetMask}, fixed = {...source,lifetime:[2,4]};
    const [retimed,other] = engine.retimeGlyphInks([source,fixed],[3,4],[3.1,3.25]);
    assert.equal(other, fixed);
    assert.equal(retimed.origin,3);
    assert.deepEqual(retimed.keys,engine.editRectangle(resetMask,{type:"trimEnd",time:.25}));
    assert.equal(source.keys,resetMask);
    assert.throws(()=>engine.retimeGlyphInks([source],[3,4],[3.1,3.25],{trim:false}), /breakpoint/);
    assert.throws(()=>engine.retimeGlyphInks([source],[3,4],[1,2]), /origin/);
}
const departures = engine.planKaraokeTransitions({entry: "none", exit: "utopia", timing: [1, 3],
    display: [0, 4], adaptive: true, glyphs: [{host: 0, unit: 0, end: 1.5}, {host: 1, unit: 1, end: 3},
        {host: 1, unit: 1, reading: true}]});
assert.deepEqual(departures.rules.map(r => [r.at, r.fitEnd]), [[3, "display"], ["exit", null], ["exit", null]]);
assert.deepEqual(engine.planKaraokeTransitions({entry: "char_fade", exit: "none", timing: [.1, .3],
    display: [0, 1], glyphs: [{host: 0}]}).rules.map(r => r.at), [0]);
assert.throws(() => engine.planKaraokeTransitions({entry: "slide_out", timing: [1, 2], display: [0, 3]}), /invalid/);
const release = engine.scanlineClock([[1.5, 2], [1, 1.25]], 2.5);
assert.deepEqual(release, {first: 1, releases: [[1.25, 1.26], [2, 2.01]]});
const sweep = engine.scanlineSweeps({notes: [[1, 1.25, 0, 1]], width: 50, left: 30, ...release});
assert.deepEqual(sweep, [[1.01, 1.25, 32, 80], [1.25, 1.26, 80, 80]]);
const paths = engine.scanlinePaths({movements: [[1, 1.5, 0, 10]], neighbors: [[1.5, 2, 10, 20]],
    bounds: [5, 15], glyphX: 5, origin: 1, resume: 1.25});
assert.deepEqual(paths, [[[.25, 0], [.5, 5], [.75, 10]]]);
assert.deepEqual(engine.scanlineBand(paths[0], {scale: 2, width: 20}), [[.25, 0, .5], [.5, 5, .5], [.75, 10, .5]]);
const band = engine.scanlineBand([[0, 0], [1, 100]], {width: 16, pulses: [
    {type: "zoom", start: 0, duration: .5, note: .5, exponent: 1},
    {type: "linear", start: .5, duration: .5, peakAt: .5, peak: 1.15},
]});
assert.deepEqual(band.filter(p => p[0] === .5), [[.5, 50, 1/1.1], [.5, 50, 1]]);
assert.deepEqual(band.find(p => p[0] === .75), [.75, 75, 1/1.15]);
assert.throws(() => engine.scanlineBand([[0, 0]], {width: 2}), /invalid/);
const lyricCells = [
    {bounds:[0,3,10,6], body:[0,20], drawing:[0,20]},
    {bounds:[20,10,10,8], body:[0,20], drawing:[4,24]},
];
const frontPoint = engine.prepareLyricFront(lyricCells);
assert.deepEqual([0,12,18,8].map(frontPoint), [[0,6],[12,6],[22,14],[8,6]]);
const columnPoint = engine.prepareLyricFront(lyricCells, {vertical:true});
assert.deepEqual([0,12,18,8].map(columnPoint), [[5,0],[25,16],[25,22],[5,8]]);
assert.deepEqual(engine.prepareLyricFront([])(2), [0,0]);
assert.throws(() => engine.prepareLyricFront([{...lyricCells[0], body:[0,0]}])(0), /invalid/);
const wipe = engine.highlightWipe({body: [0, 50], origin: 1, passes: [[1, 1.25, 50]]});
assert.deepEqual(wipe.keys.find(([t]) => t === .25), [.25, [-65536, -65536, 50, 65536]]);
for (const reverse of [false, true]) for (const vertical of [false, true]) {
    const options = {body:[0,50], drawing:[5,65], origin:.125, delay:.25, glyphLeft:3,
        passes:[[1,1.25,reverse ? 25 : 15], [1.5,1.75,reverse ? 0 : 50]], reverse, vertical};
    const rects = engine.highlightWipe({...options, waiting:true});
    const packed = engine.highlightWipe({...options, waiting:true}, {packed:true});
    assert.deepEqual([...new Float64Array(packed.keyData.buffer)], rects.keys.flat(2));
    const pair = engine.highlightWipeLayers({...options, padding:4, feather:.75}, {haloPadding:9});
    assert.deepEqual(pair.waiting, engine.highlightWipe({...options, padding:4, feather:.75, waiting:true}, {packed:true}));
    assert.deepEqual(pair.sung, engine.highlightWipe({...options, padding:4, feather:.75}, {packed:true}));
    assert.deepEqual(pair.paintKeyData, engine.highlightWipeFront({...options, padding:9}).paintKeyData);
    const {paintKeyData, front} = engine.highlightWipeFront(options);
    assert.deepEqual(front.trackRange, [0, rects.keys.length]);
    assert.deepEqual([...new Float64Array(paintKeyData.buffer)], rects.keys.flatMap(([time, rect]) =>
        [time, (reverse ? -1 : 1) * rect[Number(vertical) + 2 * Number(reverse)]]));
}
const scanRow = engine.prepareScanlineRow({
    units:[{active:true, reading_only:false, end:2}],
    glyphs:[{unit:0, reading:false, axis:[0,32], delay:0, notes:[[1,2]], parts:[[1,2,0,1]]}],
});
const scanOptions = {bounds:[0,32], origin:.25, width:4,
    pulses:[{type:"zoom", start:1, duration:.5, note:.25, exponent:1}]};
const scanPlan = scanRow.bands(0, scanOptions);
assert.equal(scanPlan.disjoint, true);
const expectedPaths = engine.scanlinePaths({...scanOptions, movements:engine.scanlineSweeps({
    notes:[[1,2,0,1]], width:32, left:0, ...engine.scanlineClock([[1,2]])})});
assert.ok(expectedPaths.length);
assert.deepEqual(scanPlan.paths.map(p => p.keys), expectedPaths.map(p => engine.scanlineBand(p, scanOptions)));
for (const {front, inverseScale, keys} of scanPlan.paths) {
    for (const [column, {trackRange:[offset, count]}] of [[1, front], [2, inverseScale]]) {
        assert.deepEqual([...new Float64Array(scanPlan.paintKeyData.buffer, 16 * offset, 2 * count)],
            keys.flatMap(k => [k[0], k[column]]));
    }
}
const scanGeometry = {ink:[4, 3, 24, 12], cellTop:2, position:[0, 0], origin:.25, width:4,
    pulses:scanOptions.pulses};
const basePaint = scanRow.paint(0, scanGeometry);
assert.deepEqual(basePaint.rows, [-1, 15]);
assert.deepEqual(basePaint.paths, scanPlan.paths);
assert.deepEqual(basePaint.paintKeyData, scanPlan.paintKeyData);
assert.deepEqual(basePaint.layers, [{rim:false, paired:false, action:"strips", rows:[-1, 15]}]);
assert.equal(basePaint.pen, null);
assert.deepEqual(scanRow.paint(0, scanGeometry, {mode:"brighten", brightness:0}).layers, []);
const scanStyle = {border:2, softness:1, rims:[[4,1],[4,1]]};
const tinted = scanRow.paint(0, scanGeometry, scanStyle);
assert.deepEqual(tinted.layers.map(l => [l.rim, l.action, l.rows]), [
    [true, "tint", [-65536, 65536]], [false, "tint", [-65536, 65536]],
]);
assert.equal(scanRow.paint(0, scanGeometry, {...scanStyle, host:[1,2,2]}).pen, 2.5);
assert.equal(scanRow.paint(0, scanGeometry, {...scanStyle, host:[1,2,2], opacity:.9}).pen, null);
assert.equal(scanRow.paint(0, scanGeometry, {...scanStyle, mode:"follow_after"}).layers[1].action, "outsideStrips");
assert.equal(scanRow.paint(0, scanGeometry, {...scanStyle, faceCompatible:false}).layers[1].action, "overlay");
assert.equal(scanRow.paint(0, scanGeometry, {...scanStyle, faceCompatible:false, solidFace:false}).layers[1].action, "strips");
assert.equal(scanRow.paint(0, scanGeometry, {...scanStyle, feather:1, shader:true}).layers[0].action, "overlay");
assert.equal(scanRow.paint(0, scanGeometry, {...scanStyle, adjustable:true}).layers[1].action, "overlay");
const movingRow = engine.prepareScanlineRow({units:[{active:true, end:2, reading_only:false}],
    glyphs:[{unit:0, reading:false, axis:[0,32], delay:0, notes:[[1,2]], parts:[[1,2,0,1]]}], transformed:true});
const movingPaint = movingRow.paint(0, scanGeometry, {...scanStyle, mode:"follow_before"});
movingRow.close();
assert.deepEqual(movingPaint.layers.map(l => [l.action, l.rows]), [
    ["cappedStrips", [1,13]], ["cappedStrips", [1,13]],
]);
const scanSources = [resetMask.map(([time, [,top,right,bottom]]) => [time,[-65536,top,right,bottom]]),
    [[0,[-4,2,65536,13]],[2,[-2,0,65536,18]]]];
for (const limits of [undefined, movingPaint.rows]) {
    const pieces = engine.cutScanlineMasks(...scanSources, movingPaint.paths, {width:4, rows:limits});
    for (const [index, label] of ["left","right"].entries()) {
        const original = scanSources[index];
        const outside = engine.editRectangle(original, {type:"outside", left:index === 0, offset:index ? 2 : -2,
            paths:movingPaint.paths.map(p => p.keys)});
        const rows = (keys, top, bottom) => engine.editRectangle(keys, {type:"rows", top, bottom});
        assert.deepEqual(pieces[label], limits ? {outside:rows(outside, ...limits), above:rows(original, -65536, limits[0]),
            below:rows(original, limits[1], 65536)} : {outside});
    }
}
assert.throws(() => engine.cutScanlineMasks(...scanSources, [], {width:4}), /invalid/);
assert.throws(() => scanRow.paint(0, {...scanGeometry, scale:[0,1]}), /invalid/);
assert.throws(() => scanRow.paint(0, scanGeometry, {opacity:-1}), /invalid/);
assert.throws(() => scanRow.bands(1, scanOptions), /invalid/);
assert.throws(() => scanRow.bands(0, {...scanOptions, scale:0}), /invalid/);
scanRow.close();
scanRow.close();
assert.throws(() => scanRow.bands(0, scanOptions), /closed/);
const fragment = {fragment:[2,8], delay:.25, passes:[[1,2,0,10,0],[2.5,2.5,0,10,1]]};
for (const reverse of [false, true]) {
    const points = engine.replacementClock({...fragment, reverse});
    assert.deepEqual(points, [[1.45,0],[2.05,1],[2.75,1],[2.75,1]]);
    const paint = engine.replacementPaint({points, ink:[[0,0,10,8]], slope:.5, padding:1, reverse,
        glyphs:[[1,0,0,1,2,3,.25], [1,0,0,1,6,3,1]]});
    assert.deepEqual(paint.glyphs.map(g => g.front.trackRange), [[0,4],[4,4]]);
    const sign = reverse ? -1 : 1;
    for (const [i, g] of paint.glyphs.entries()) {
        assert.deepEqual(g.axis, [sign, sign*.5]);
        const keys = new Float64Array(paint.paintKeyData.buffer, paint.paintKeyData.byteOffset + i*64, 8);
        const offset = sign * ([2,6][i]+1.5);
        assert.deepEqual([...keys], points.flatMap(([t,p]) => [t-[.25,1][i], (reverse ? -15 : -1)+16*p-offset]));
    }
}
assert.throws(() => engine.replacementClock({...fragment, fragment:[20,30]}), /coverage/);
assert.throws(() => engine.replacementPaint({points:[[1,0]], ink:[], glyphs:[]}), /invalid/);
const targets = [{id: "fill", start: 2, end: 4}, {id: "rim", start: 2, end: 4},
    {id: "marker", start: 2, end: 4, origin: 1}];
const sharedClocks = [{id:"face", start:1, end:4}, {id:"outline", start:1, end:4},
    {id:"echo",start:1,end:4,origin:.5}, {id:"decoration",start:0,end:4}];
const rowClips = engine.fitLyricRow([
    {at:"enter", duration:.25, targets:[0,1,2]},
    {at:2, duration:.4, targets:[0,1,2]},
    {at:4, duration:1, fitEnd:"display", targets:[3]},
], sharedClocks, {adaptive:true, displayEnd:4});
assert.equal(rowClips.clips.length, 4);
assert.equal(rowClips.rules[2], null);
assert.equal(rowClips.timelines[0], rowClips.timelines[1]);
assert.notEqual(rowClips.timelines[0], rowClips.timelines[2]);
assert.deepEqual(rowClips.timelines[2].map(c => [c.rule,c.start,c.duration]), [[0,.5,.25],[1,1.5,.4]]);
assert.deepEqual(rowClips.timelines[3], []);
const visualClips = [{start:-.25, duration:.25, channels:["opacity"]},
    {start:0, duration:.5, channels:["opacity"]}, {start:.125, duration:.25, channels:["opacity"], compose:true}];
const visualNodes = sharedClocks.map((n, i) => ({...n, clips:i === 3 ? [] : [0,1,2]}));
const boundClips = engine.bindVisualTimelines(visualClips, visualNodes);
assert.equal(boundClips[0], boundClips[1]);
assert.equal(boundClips[0], boundClips[2]);
assert.equal(boundClips[0][2], visualClips[2]);
assert.deepEqual(boundClips[3], []);
assert.throws(() => engine.bindVisualTimelines(visualClips, [{id:"short",start:0,end:1,clips:[0]}]), /short: animation starts before/);
assert.throws(() => engine.bindVisualTimelines(visualClips, [{id:"short",start:.25,end:.49,clips:[1]}]), /short: animation extends/);
assert.throws(() => engine.bindVisualTimelines(visualClips, [{start:0,end:1,clips:[1,1]}]), /overlapping.*opacity/);
assert.throws(() => engine.bindVisualTimelines(visualClips, [{start:0,end:1,clips:[1,1],referenceChannels:["opacity"]}]), /reference/);
assert.throws(() => engine.bindVisualTimelines(visualClips, [{start:0,end:1,clips:[.5]}]), /invalid clip index/);
const fitted = engine.bindLyricRules([
    {at: "enter", duration: 1, offset: .25, targets},
    {at: 3, duration: 2, fitEnd: "before_exit", targets: targets.slice(0, 1)},
    {at: 4, duration: 1, fitEnd: "display", targets},
], {enterScale: .5, adaptive: true, timingEnd: 4, displayEnd: 4});
assert.deepEqual(fitted, [
    {hold: true, prefix: 1, clips: [
        {id: "fill", clock: 0, start: .125, duration: .5},
        {id: "rim", clock: 0, start: .125, duration: .5},
        {id: "marker", clock: 1, start: 1.125, duration: .5}]},
    {hold: false, prefix: .5, clips: [{id: "fill", clock: 0, start: 1, duration: 1}]}, null,
]);
assert.deepEqual(engine.motionIntervals(.1, .9, [
    {origin: .2, start: .1, end: .4, compose: true},
    {origin: .1, start: .3, end: .65},
]), [
    {first: .1, stop: .3, composed: false, active: []},
    {first: .3, stop: .4, composed: true, active: [0]},
    {first: .4, stop: .6, composed: true, active: [0, 1]},
    {first: .6, stop: .75, composed: true, active: [1]},
    {first: .75, stop: .9, composed: true, active: []},
]);
const face = engine.openFont(new Uint8Array(await readFile(new URL("../../tests/fonts/DejaVuSans.ttf", import.meta.url))));
const measured = face.shape("AV", {size: 32});
assert.deepEqual(measured.glyphs.map(g => g.cluster), [0, 1]);
assert.equal(measured.glyphs[1].x, measured.glyphs[0].advance);
assert.equal(measured.width, measured.glyphs.reduce((w, g) => w + g.advance, 0));
assert(measured.glyphs[0].contours.length);
assert.equal(face.shape("時", {size: 24}), null);
assert.deepEqual(face.missingCodePoints("時\\N時\u2060\t\\h\u{10ffff}"), [0x6642, 0x10ffff]);
const rtl = face.shape("אבג", {size: 32, contours: false});
assert.deepEqual(rtl.glyphs.map(g => g.cluster), [2, 1, 0]);
const fallback = engine.openFont(new Uint8Array(await readFile(new URL("../../tests/fonts/KaraTestCJK.ttf", import.meta.url))));
const mixed = face.shape("A時", {size: 32, fallbacks: [fallback]});
assert.deepEqual(mixed.glyphs.map(g => g.face), [0, 1]);
assert.equal(mixed.width, measured.glyphs[0].advance + fallback.shape("時", {size: 32}).width);
const pathWord = face.outlineText("A時", {size:32, alignment:5, fallbacks:[fallback]});
assert.deepEqual(pathWord.faces.map(f => f.index), [0,1]);
assert.equal(pathWord.faces[1].emRatio, 1000/1209);
assert.deepEqual(pathWord.bounds, [-mixed.width/2,-mixed.height/2,mixed.width,mixed.height]);
assert.ok(pathWord.contours.length > 1 && pathWord.contours.every(c => c.closed));
const pointCount = pathWord.contours.reduce((n,c) => n + 1 + c.segments.reduce((k,s) => k + s.length/2, 0),0);
assert.throws(() => face.outlineText("A時", {size:32, fallbacks:[fallback], maxPoints:pointCount-1}), /point budget/);
assert.equal(face.outlineText("時", {size:32}), null);
assert.deepEqual(face.outlineText(" ", {size:32, maxPoints:1}).contours, []);
assert.ok(face.outlineText("A\\NB", {size:32}).bounds[3] < face.outlineText("A\nB", {size:32}).bounds[3]);
const ligatures = face.shapeClusters("office ffi", {size: 40}).clusters;
assert.deepEqual(ligatures.map(c => c.text), ["o", "ffi", "c", "e", " ", "ffi"]);
assert.deepEqual(ligatures.map(c => c.glyphRange), [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 6]]);
const ownership = engine.measureTextRanges({cells: ligatures, length: 10, units: [[0, 6], [6, 10], [1, 3]]});
assert.deepEqual(ownership.owners, [0, 0, 0, 0, 1, 1]);
assert.deepEqual(ownership.units[2], {split: true, indices: []});
assert.deepEqual(face.shapeClusters("Á時", {size: 32, fallbacks: [fallback], palt: true}).clusters
    .map(c => [c.start, c.end]), [[0, 2], [2, 3]]);
assert.equal(face.shapeClusters("時", {size: 32}), null);
assert.throws(() => face.shapeClusters("A ́", {size: 32}), /unsupported cluster at source offset 2/);
const shapedBody = face.shapeClusters("AV", {size: 40});
const shapedReading = face.shapeClusters("ffi", {size: 20});
const row = (line, textSize) => ({bounds: [0, 0, line.metrics[0], line.metrics[1]],
    cells: line.clusters.map(c => ({...c, baseline: line.metrics[3], border: textSize/20}))});
const rubyInput = {body: row(shapedBody, 40), readings: [{unit: 1, ...row(shapedReading, 20)}],
    units: [{start: 0, end: 1}, {start: 1, end: 2}]};
const rubyPlan = engine.layoutRuby(rubyInput);
assert.deepEqual(rubyPlan.sourceUnitRanges, [[0, 1], [1, 2]]);
const baseline = shapedBody.metrics[3], bodyHeight = rubyPlan.body.bounds[3];
assert.deepEqual(rubyPlan.rowMetrics, [baseline, baseline + 2, bodyHeight + 2 - baseline,
    -2 - (rubyPlan.readings[0].bounds[1] - 1)]);
const emptyRow = {bounds: [0,0,0,0], cells: []};
assert.deepEqual(engine.layoutRuby({body: emptyRow, readings: [], units: []}).rowMetrics, [0,0,0,0]);
const clusterPlan = engine.layoutRuby({body: row(shapedReading, 20), readings: [],
    units: [[0,0],[0,1],[1,1],[1,3],[3,3]].map(([start,end]) => ({start,end}))});
assert.deepEqual(clusterPlan.sourceUnitRanges, [[1,4]]);
assert.deepEqual(rubyPlan.body.placements, [[0, 0, 0, 0, 0], [0, 0, 0, 0, 0]]);
assert(rubyPlan.readings[0].bounds[1] < 0);
assert.equal(rubyPlan.readings[0].bounds[0] + shapedReading.metrics[0]/2,
    shapedBody.clusters[1].bounds[0] + shapedBody.clusters[1].bounds[2]/2);
assert.equal(engine.layoutRuby({...rubyInput, rightToLeft: true}).body.placements[1][4],
    rubyPlan.body.bounds[2] - 2*shapedBody.clusters[1].bounds[0] - shapedBody.clusters[1].bounds[2]);
// A shaped ligature can span multiple lyric units before independent syllable animation.
{
    const glyph = {start:0, end:3, text:"ffi", bounds:[0,0,18,13], ink:[1,2,16,10],
        position:[.25,-.5], em:15, baseline:11, border:1};
    const body = {bounds:glyph.bounds, cells:[glyph]};
    const units = [{start:0,end:1}, {start:1,end:3}];
    const plain = engine.placeMeasuredRows({body, units}).body.cells[0];
    assert.deepEqual(plain, {sourceUnits:[0,2], position:[.25,-.5], bounds:glyph.bounds, ink:glyph.ink,
        gap:0, fontAdvance:null});
    const reading = {unit:0, bounds:[0,0,8,7], cells:[{...glyph, start:0, end:1, text:"i",
        em:8, position:[1,.5], bounds:[0,0,8,7], ink:[1,0,6,6], baseline:6}]};
    const input = {body, units:[{start:0,end:3}], readings:[reading], rightToLeft:true};
    const arranged = engine.placeMeasuredRows(input), reference = engine.layoutRuby(input);
    assert.deepEqual(arranged.bounds,reference.bounds);
    const [cursor,clear,dx,dy,reflect] = reference.readings[0].placements[0];
    assert.deepEqual(arranged.readings[0].cells[0].position, [1+cursor+clear+dx+reflect,.5+dy]);
    assert.throws(() => engine.placeMeasuredRows({...input,units}), /cluster/);
    assert.throws(() => engine.placeMeasuredRows({...input,spaceWidthPercent:9}), /spacing/);
    assert.throws(() => engine.placeMeasuredRows({body,units:[{start:0,end:2}]}), /outside lyric unit/);
    assert.throws(() => engine.placeMeasuredRows({...input,readings:[{...reading,unit:2}]}), /reading unit/);
}
const lyricSource = engine.parseDocument("[Script Info]\nPlayResX: 192\nPlayResY: 120\n[Events]\n" +
    String.raw`Format: Start, End, Text
Dialogue: 0:00:00.25,0:00:01.75,{\k30}AV|a{\k20}#|ve{\k20}M|!mi`);
const lyricRow = face.layoutAssEvent(lyricSource.records.at(-1), {size: 40});
assert.equal(lyricRow.body.text, "AVM");
assert.deepEqual(lyricRow.body.cells.map(c => c.unit), [0, 0, 1]);
assert.deepEqual(lyricRow.readings.map(r => r.text), ["a", "ve", "mi"]);
assert.deepEqual(lyricRow.readings[1].cells.map(c => c.timing), [[.55, .65], [.65, .75]]);
const guideAss = String.raw`[Script Info]
PlayResX: 320
PlayResY: 180
[Events]
Format: Start, End, Text
Dialogue: 0:00:01.00,0:00:02.00,{\k50}🛸|!a{\k50}V`;
const selectionAss = String.raw`[Script Info]
PlayResX: 320
PlayResY: 180
[Events]
Format: Start, End, Style, Name, Effect, Text
Comment: 0:00:01.00,0:00:02.00,Default,Lead,karaoke:source:v1:karaoke:verse%3A1:A%3AB,{\k50}A
Dialogue: 0:00:02.00,0:00:03.00,Other,Back,A:B,{\k50}🛸`;
const filtered = face.layoutTrack(selectionAss, {size:32,track:{select:{actor:["Lead","Solo"],effect:"A:B"}}});
assert.deepEqual(filtered.lines.map(l=>l.id), ["verse:1"]);
assert.deepEqual(face.layoutTrack(selectionAss, {size:32,track:{select:{id:[]}}}).lines, []);
assert.throws(() => engine.readLyricSources(selectionAss, {owner:""}), /owner cannot be empty/);
const [vocal] = engine.readLyricSources(selectionAss, {select:{actor:"Lead"}});
assert.deepEqual([vocal.record, vocal.id, vocal.display, vocal.style, vocal.actor, vocal.effect],
    [5,"verse:1",[1,2],"Default","Lead","A:B"]);
assert.deepEqual(vocal.textData.timing, [[0,"k",0.5]]);
assert.deepEqual(engine.readLyricSources(engine.parseDocument(selectionAss), {records:[vocal.record]}), [vocal]);
const guideSlot = {size: 20, advance: 0.825, path: [{start: [0, -0.5], segments: [[1,-0.5],[1,0],[0,0]]}]};
const guideLayout = {size: 36, guideSymbols: {"🛸": guideSlot}};
const guided = face.layoutTrack(guideAss, guideLayout).lines[0].layout;
const markerCell = guided.body.cells[0];
assert.deepEqual([markerCell.text, markerCell.start, markerCell.end, markerCell.unit], ["🛸",0,1,0]);
assert.equal(markerCell.bounds[2], 16);
assert.deepEqual(markerCell.ink.slice(2), [20,10]);
assert.equal(guided.readings[0].text, "a");
assert(face.exportTrack(guideAss, guideLayout, {end: 2, highlight: {type:"wipe",color:0xff000000}}).length > 1000);
assert.throws(() => face.layoutTrack(guideAss, {size:36}), /unsupported cluster at source offset 0/);
assert.throws(() => face.layoutTrack(guideAss, {size:36,guideSymbols:{" ":guideSlot}}), /nonblank/);
function guidedWipe(layoutOptions, direction) {
    const highlight = {type:"wipe", color:0xff000000};
    if (direction !== undefined) highlight.reverse = direction;
    return face.exportTrack(guideAss, {...guideLayout, ...layoutOptions}, {end:2, highlight});
}
assert.deepEqual(guidedWipe({rightToLeft:true}), guidedWipe({rightToLeft:true}, true));
assert.deepEqual(guidedWipe({reverseTiming:true}), guidedWipe({reverseTiming:true}, true));
assert.deepEqual(guidedWipe({rightToLeft:true, reverseTiming:true}),
    guidedWipe({rightToLeft:true, reverseTiming:true}, false));
assert.notDeepEqual(guidedWipe({rightToLeft:true}), guidedWipe({rightToLeft:true}, false));
const scatterHook = seed => face.exportTrack(guideAss, {...guideLayout,
    track:{transitions:{exit:"scatter_out",seed}}}, {end:4});
assert.deepEqual(scatterHook(-1), scatterHook(4294967295));
assert.notEqual(Buffer.compare(scatterHook(0), scatterHook(37)), 0);
for (const [entry, exit] of [["slide_in","slide_out"],["tracking_in","rise"],["wave_in","fade"],["utopia","utopia"],["utopia","converge_out"]]) {
    assert(face.exportTrack(guideAss, {...guideLayout,track:{transitions:{entry,exit}}}, {end:2}).length > 1000);
}
for (const [entry, exit] of [["glow_in", "glow_out"], ["stretch_in", "stretch_out"]]) {
    const layout = {...guideLayout, track: {transitions: {entry, exit}}};
    assert.notDeepEqual(face.exportTrack(guideAss, layout, {end: 3}),
        face.exportTrack(guideAss, layout, {end: 3, shine: 0xff250000}));
}
const flashTrack = (strokeFlash, shine) => face.exportTrack(guideAss, guideLayout, {end:3, strokeFlash, shine});
assert.notDeepEqual(flashTrack(false), flashTrack(true));
assert.notDeepEqual(flashTrack(true), flashTrack(true, 0x00ffff00));
const feathered = (feather, frontColor) => face.exportTrack(guideAss, guideLayout,
    {end: 3, highlight: {type: "wipe", color: 0x00ffff00, outlineColor: 0xaa002200, feather, frontColor}});
assert.notDeepEqual(feathered(6), feathered(6, 0xf3c00000));
assert.deepEqual(feathered(0), feathered(0, 0xf3c00000));
assert.throws(() => feathered(-1), /negative wipe feather/);
const snowTrack = {particles:{kind:"snow",rate:3}, transitions:{entry:"snow",exit:"char_drip"}};
const snowHook=face.exportTrack(guideAss,{...guideLayout,track:snowTrack},{end:4});
assert.notEqual(Buffer.compare(snowHook,face.exportTrack(guideAss,guideLayout,{end:4})),0);
assert.throws(()=>face.exportTrack(guideAss,{...guideLayout,track:{...snowTrack,particles:{
    kind:"snow",maxParticles:1}}},{end:4}),/particle budget/);
const zoomOutput = {end:2,highlight:{type:"wipe",pulse:"zoom",color:0xff000000}};
const zoomHook = level => face.exportTrack(guideAss, guideLayout, {...zoomOutput,
    highlight:{...zoomOutput.highlight,curveLevel:level}});
assert.deepEqual(zoomHook(0),zoomHook(1));
assert.notDeepEqual(zoomHook(1),zoomHook(5));
assert.throws(() => zoomHook(6), /curve level/);
const sourceDraws = [];
function showLyricCell(cell, size, [first, stop]) {
    sourceDraws.push({first, stop, text: {value: cell.text, size, alignment: 7},
        transform: [1, 0, 0, 1, 46 + cell.position[0], 56 + cell.position[1]]});
}
for (const cell of lyricRow.body.cells) {
    for (const note of lyricRow.clocks[cell.unit].timing) showLyricCell(cell, 40, note);
}
for (const reading of lyricRow.readings) {
    for (const cell of reading.cells) showLyricCell(cell, 20, cell.timing);
}
const sourceSong = engine.exportDraws({width: 192, height: 120, end: 2, sourceFps: 32, fonts: [face], draws: sourceDraws});
assert.equal(createHash("sha256").update(sourceSong).digest("hex"), "e0bef1eaa5437b3c6952fb4c63eabd6fc7bbd8c7fe592ffbf2e47071985b2add");
const graded = sourceDraws.map(draw => ({...draw, gradient: draw.text.size === 40
    ? {axis:"y", fill:[[16,[240,60,180]], [55,[42,160,80]], [96,[10,30,140]]]}
    : {space:"local", fill:[[-4,[20,220,240]], [16,[160,50,230]]]}}));
const gradientSong = engine.exportDraws({width: 192, height: 120, end: 2, sourceFps: 32, fonts: [face], draws: graded});
assert.equal(createHash("sha256").update(gradientSong).digest("hex"), "c6d09063b13de7e1bd9edc02c92e4ae823bfd8f615550a52cca5bbd7223702c0");
assert.throws(() => engine.exportDraws({width:192,height:120,end:2,fonts:[face],
    draws:[{...sourceDraws[0],gradient:{fill:[[1,[1,2,3]],[0,[4,5,6]]]}}]}), /strictly ordered/);
const trackAss = String.raw`[Script Info]
PlayResX: 640
PlayResY: 360
[Events]
Format: Start, End, Text
Dialogue: 0:00:03.60,0:00:04.60,{\k50}Q|q{\k20}v
Dialogue: 0:00:01.00,0:00:02.00,{\k60}A|rub
Dialogue: 0:00:02.30,0:00:03.30,{\k20}f fi
Dialogue: 0:00:10.00,0:00:11.00,{\k50}B
Dialogue: 0:00:11.80,0:00:12.80,{\k30}VV|aa
Dialogue: 0:00:00.00,0:00:00.00,ignored\Nannotation
Comment: 0:00:00.00,0:00:01.00,{\k80}comment`;
const trackOptions = {size: 40, track: {region: [10, 20, 615, 320]}};
const trackPlan = face.layoutAssTrack(trackAss, trackOptions);
assert.deepEqual(trackPlan.lines.map(l => [l.layout.body.text, l.row]),
    [["A", 0], ["f fi", 1], ["Qv", 0], ["B", 0], ["VV", 1]]);
const cueAss = String.raw`[Script Info]
PlayResX: 320
PlayResY: 180
[Events]
Format: Start, End, Text
Dialogue: 0:00:02.50,0:00:04.00,{kara:v1 cue id=count preset=test placement=inline}{\k50}A|a{\k30}V`;
for (const [preset, expected] of [
    [{type:"bars", width:45}, "a9e83c8e231646d85acff896636bb2fa95bdaf4b80cf24d5b007143382fc13e4"],
    [{type:"volume", flashes:2}, "d687441c617857c69e457f24e85bb694275298844bc593613469e1b3fb2ecfab"],
]) {
    const layout = {size:40, track:{cues:{test:{...preset, lead:1.5, duration:1.5, height:26, border:1,
        before:0x2a78c800, after:0xdc50a000, outlineColor:0x2a78c800}}}};
    const output = {end:5, sourceFps:24};
    const [cue] = face.layoutAssTrack(cueAss, layout).lines[0].cuePlan.cues;
    assert.deepEqual(cue.lifetime, [1, 2.5]);
    const hook = face.exportTrack(cueAss, layout, output);
    assert.equal(createHash("sha256").update(hook).digest("hex"), expected);
    assert.deepEqual(engine.exportDraws({width:320, height:180, fonts:[face], ...output,
        draws:[{track:{source:cueAss, layout}}]}), hook);
}
assert.throws(() => face.exportTrack(cueAss, {size:40, track:{cues:{other:{type:"bars"}}}}), /unknown preset/);
assert.equal(engine.spritePath("ripple").length, 2);
assert.equal(engine.spritePath("snow").length, 8);
const symbolDraw = {first:0, stop:1, path:{icon:"note8", size:21.25}};
const symbolScene = {width:80, height:60, end:1};
assert.deepEqual(engine.exportDraws({...symbolScene, draws:[symbolDraw]}),
    engine.exportDraws({...symbolScene, paths:{note:engine.cueIcon("note8",21.25)},
        draws:[{...symbolDraw, path:{shape:"note"}}]}));
const wipeCueLayout = {size:40,track:{cues:{test:{type:"wipe",shape:"star",count:3,spacing:2,
    direction:"right_to_left",progress:"stepped",lead:1,duration:1}}}};
const withTargets = face.layoutTrack(cueAss, {...wipeCueLayout,track:{...wipeCueLayout.track,includeTargets:true}});
const measuredLine = withTargets.lines[0].targets;
const measuredCatalog = engine.prepareLyricTargets(measuredLine);
const selectedRole = role => measuredCatalog.query({roles:[role]}).map(i=>measuredLine.targets[i]);
assert.equal(selectedRole("cue_icon").length, 3);
assert.equal(new Set(selectedRole("cue_icon").map(t=>measuredLine.parents[t.id])).size, 1);
assert.equal(selectedRole("character")[0].fontSize, 40);
assert.deepEqual(engine.lyricRuleClocks(selectedRole("segment")).map(c=>c.interval),
    selectedRole("segment").map(s=>s.timing[0]));
const motions = (entry, exit, options = {}) => engine.planKaraokeTransitions({
    entry, exit, timing:[2.5,3.3], display:[1.5,4], targets:measuredLine, height:180, ...options
}).rules;
const measuredGlyphs = measuredLine.targets.filter(t => t.role === "character" || t.role === "ruby");
const spin = motions("tilt_pop","spin_flip");
const bodyEntrance = spin.find(r => r.target === 0 && r.effect === "tilt_pop");
assert.deepEqual(bodyEntrance.motion, {effect:"tilt_pop", rate:"linear",
    parameters:[...measuredGlyphs[0].center,measuredGlyphs[0].cellLeft,measuredGlyphs[0].baseline]});
const rubyIndex = measuredGlyphs.findIndex(t=>t.role==="ruby");
const rubyDrip = motions("none","char_drip").find(r=>r.target===rubyIndex);
assert.deepEqual(rubyDrip.motion.parameters,[measuredGlyphs[rubyIndex].readingEdges[1],0,0]);
const individualDrip = motions("none","char_drip",{exitUnit:"character"}).find(r=>r.target===rubyIndex);
assert.deepEqual(individualDrip.motion.parameters,[measuredGlyphs[rubyIndex].cellRight,0,0]);
const slide = row => motions("slide_in","none",{row})[0].motion.parameters[0];
assert.equal(slide(0),-slide(1));
assert(slide(0)<0);
measuredCatalog.close();
const wiped = face.layoutTrack(cueAss,wipeCueLayout).lines[0].cuePlan.cues[0];
assert.deepEqual(wiped.size,[64,20]);
assert.deepEqual(wiped.parts.map(p=>p.after),[false,true,false,true,false,true]);
assert.deepEqual(wiped.parts[0].clip.slice(0,2).map(k=>k[0]),[0,0]);
assert(face.exportTrack(cueAss,wipeCueLayout).length > 0);
const textCueLayout = {size:40,track:{cues:{test:{type:"text",labels:["III","2","1"],fonts:[0]}}}};
const labels = face.layoutTrack(cueAss,textCueLayout).lines[0].cuePlan.cues[0];
assert.deepEqual(labels.parts.map(p=>p.symbol.label[0]),["III","2","1"]);
assert(labels.parts[1].rect[0] > 0);
assert.deepEqual(face.exportTrack(cueAss,textCueLayout,{end:5}),
    engine.exportDraws({width:320,height:180,end:5,fonts:[face],draws:[{track:{source:cueAss,layout:textCueLayout}}]}));
assert.throws(()=>face.layoutTrack(cueAss,{size:40,track:{cues:{test:{type:"text",labels:[]}}}}),/labels must match/);
const insideCue = cueAss.slice(0, cueAss.indexOf("{kara:")) +
    String.raw`{\k40}W{kara:v1 cue id=count preset=test placement=inline}M|a{\k10}#|bbb`;
const insideLayout = {size:40, border:1, readingWipes:true, track:{cues:{test:{type:"bars",width:45,height:26}}}};
const [interiorLine] = face.layoutAssTrack(insideCue, insideLayout).lines;
assert.deepEqual(interiorLine.layout.clocks[0].readingWipe.map(p=>p.slice(0,2)), [[2.5,2.9],[2.9,2.93],[2.93,2.94],[2.94,3]]);
assert(Math.abs(interiorLine.layout.clocks[0].readingWipe[2][3] - .7972972972972973) < 1e-12);
const lamp = engine.planSignalCue({shape:"star", steps:[1,2,3], hostSize:40, hostBorder:2, countdown:1, transition:.5});
assert.deepEqual(lamp.size,[50,20]);
assert.deepEqual(lamp.lamps,[[30,2,2.5,.25],[0,2.5,3,.25]]);
assert.deepEqual(lamp.shine,[10,7.199999999999999,2]);
const sungInReverse = cueAss.slice(0,cueAss.indexOf("{kara:")) + String.raw`{\k10}A|a{\k20}#|b{\k40}B`;
const [reversed] = face.layoutAssTrack(sungInReverse, {size:40,reverseTiming:true}).lines;
assert.deepEqual(reversed.layout.readings,[]);
assert.deepEqual(reversed.layout.clocks.map(c=>c.timing.map(pair=>pair.map(t=>Math.round(t*100)))),
    [[[280,320]],[[250,280]]]);
const selectedTrack = face.layoutAssTrack(trackAss, {size: 40, track: {records: [trackPlan.lines[3].record]}});
assert.deepEqual(selectedTrack.lines.map(l => l.layout.body.text), ["B"]);
const occupiedTrack = record => ({source:trackAss, layout:{size:40, track:{policy:"strict",position:[5,8],alignment:"left",records:[record]}}});
const paired = [trackPlan.lines[0],trackPlan.lines[1]].map(l=>occupiedTrack(l.record));
const coordinated = engine.layoutTracks(paired,[face]);
assert.deepEqual(coordinated.conflicts,[]);
assert.equal(coordinated.tracks[0].lines[0].display[1],coordinated.tracks[1].lines[0].display[0]);
const sameSourceViews = engine.layoutTracks([paired[0],paired[0]],[face]);
assert.deepEqual(sameSourceViews.conflicts,[]);
assert.deepEqual(sameSourceViews.tracks[0],sameSourceViews.tracks[1]);
const sharedScene = {width:640,height:360,end:6,fonts:[face],draws:paired.map(track=>({track}))};
assert.notDeepEqual(engine.exportDraws({...sharedScene,reconcileTracks:true}),engine.exportDraws(sharedScene));
const duplicateAss = trackAss + "\n" + trackAss.split("\n").find(l=>l.includes("A|rub"));
const duplicates = face.layoutTrack(duplicateAss,{size:40}).lines.filter(l=>l.layout.body.text==="A");
assert.equal(duplicates[1].id,duplicates[0].id + ":1");
assert.equal(face.layoutTrack(duplicateAss,{size:40,track:{records:[duplicates[1].record]}}).lines[0].id,duplicates[1].id);
const trackHook = face.exportAssTrack(trackAss, trackOptions, {end: 14, sourceFps: 12});
assert.equal(createHash("sha256").update(trackHook).digest("hex"),
    "11ca57c6b15b62d95363fc34534351c217e80310053d5b87f324c765fa870c85");
const canvas = {width: 640, height: 360, end: 14, sourceFps: 12, fonts: [face]};
const trackLayer = {track: {source: trackAss, layout: trackOptions, fonts: [0], rubyFonts: [0]}};
assert.deepEqual(engine.exportDraws({...canvas, draws:[trackLayer]}), trackHook);
assert.throws(() => engine.exportDraws({...canvas, width: 192, draws:[trackLayer]}), /canvas dimensions/);
assert.throws(() => engine.exportDraws({...canvas, draws:[{track:{...trackLayer.track, fonts:[3]}}]}), /font index/);
const {fonts: _fonts, ...savedCanvas} = canvas;
assert.deepEqual(engine.exportSceneJson(new TextEncoder().encode(JSON.stringify({...savedCanvas, draws:[trackLayer]})), [face]), trackHook);
const trackResources = engine.sceneResources({...canvas, draws:[trackLayer]});
assert.deepEqual(engine.sceneResourcesJson(new TextEncoder().encode(JSON.stringify({...savedCanvas, draws:[trackLayer]})), [face]), trackResources);
function compareResources(hook, {mask, data, shader, metadata}) {
    const text = new TextDecoder().decode(hook);
    for (const [name, raw, stride] of [["KARAMASK", mask, 2048], ["KARADATA", data, 32768]]) {
        const block = text.split(`//!TEXTURE ${name}\n`)[1].split("\n\n")[0];
        assert.deepEqual(raw, new Uint8Array(Buffer.from(block.split("\n").at(-1), "hex")));
        assert.deepEqual(metadata[name], [2048, raw.length / stride]);
    }
    assert.equal(shader, text.split("//!BIND KARADATA\n")[1]);
}
compareResources(trackHook, trackResources);
assert.deepEqual(trackResources.metadata.time, {version:1, start:0, end:14});
assert.throws(() => engine.exportSceneJson(new Uint8Array([255])), /expected|EOF/);
assert.throws(() => engine.sceneResourcesJson(new Uint8Array([255])), /expected|EOF/);
assert.throws(() => engine.exportDraws({...canvas, draws:[], motions:{spin_flip:{source:"alpha=1.;"}}}), /reserved/);
assert.throws(() => engine.measurePolyline([[0,0],[1,1]]).prefix(-Infinity), /finite/);
const secondVoice = {track:{...trackLayer.track, output:{color:0xf0286400}}};
const title = {first:0, stop:4, transform:[1,0,0,1,320,250], text:{value:"Opening", size:40}};
const mix = draws => createHash("sha256").update(engine.exportDraws({...canvas, draws})).digest("hex");
assert.notEqual(mix([trackLayer, title, secondVoice]), mix([secondVoice, title, trackLayer]));
const trackRamp = {colors:[[0,255,255],[100,20,255]], axis:"x", positions:[.1,.9], channel:"both"};
const renderRamp = (gradient, afterGradient) => face.exportTrack(trackAss, trackOptions, {
    gradient, afterGradient, highlight:{type:"switch", color:0xffffff00}});
assert.deepEqual(renderRamp({...trackRamp, units:[{text:"A",reading:"other"}]}), renderRamp());
const matchRamp = {...trackRamp, units:[{text:"A",reading:"rub"}]};
assert.notDeepEqual(renderRamp(matchRamp), renderRamp(undefined, matchRamp));
assert.throws(() => renderRamp({...trackRamp,positions:[.5,.5]}), /increasing position/);
assert.throws(() => face.exportAssTrack(trackAss, trackOptions, {maxBytes: 1}), /budget/);
const paintedTrack = (layout, output) => createHash("sha256").update(face.exportAssTrack(
    trackAss, {...trackOptions, ...layout}, {end: 14, sourceFps: 12, ...output})).digest("hex");
const noteColor = {color: 0x1ea0d200, rubyColor: 0x9c2d5a00};
assert.equal(paintedTrack({}, {highlight:{type:"switch", ...noteColor}}),
    "064ceacb52f804b7cb14af39eb53606eff5ddf7bb8ffe6311010d6b48183de93");
assert.equal(paintedTrack({}, {highlight:{type:"wipe", ...noteColor}}),
    "2c1ab4e4567903ff747e129d601a9e6ff696aaeb6ad23e80a3dafe523d266b88");
assert.equal(paintedTrack({}, {highlight:{type:"wipe", reverse:true, angle:19, readingUnits:true, ...noteColor}}),
    "2933f161b15e3a55d3ca3f9a1d02151be0489dd7c56be9f3048bbe9aa3658e77");
assert.equal(paintedTrack({border:2}, {rubyOutlineColor:0x10203000, shadow:[3,3]}),
    "f6497dc902cc8e14d638c3659de9d1c6c7f71a8c52ae493154be5ae60404e00c");
// Native libplacebo renders the same colored entrance and exit at every fixture frame.
for (const [entry, exit, unit, digest] of [
    ["fade", "fade", "preset", "411285047205aee19de4c149f5d88b66b8ad60f43b1ba4ac968ccc54cf84c8f3"],
    ["char_fade", "char_fade", "preset", "08bdda46d8279c878ad7d01f496bc8a4fd7744f19d6e3328bfcc8ea098b96f02"],
    ["tilt_pop", "spin_flip", "preset", "d055df923a6d82cdb526d152b317d542caf0a6e8b2efaf48fa96e8c5b72e5f5c"],
    ["tilt_pop", "spin_flip", "character", "94cd4e6b09b38eaa822f09d9bc98bf0db1b1b2b199c1fdd1a4ee3e3af2537e2c"],
    ["fade", "spin_flip", "preset", "f9d50ee01843ff5ef62c7182f2a41f725fc0d8c2e3df853f1bdbdd7f7848c938"],
    ["tilt_pop", "fade", "preset", "7b7682e0e65bbe7a13f740e4bbd1129556dba5c2b300f67c6aa5fcb83e229e98"],
]) {
    const transitions = {entry, exit, entryUnit:unit, exitUnit:unit};
    const layout = {track:{...trackOptions.track, transitions}};
    assert.equal(paintedTrack(layout, {highlight:{type:"switch",color:0x1ea0d200}}), digest);
}
const layerPaint = {
    glow: {color:0x5ac83c00, blur:3.25, border:4, opacity:.65},
    afterGlow: {color:0x1ec8aa00, blur:3.25, border:4, opacity:.38},
    secondaryOutline: {color:0x96285a00, width:1.85},
    afterSecondaryOutline: {color:0x5a4b8c00, width:2.75},
};
const strokeMotion = {border:2, track:{...trackOptions.track, transitions:{entry:"tilt_pop", exit:"spin_flip"}}};
assert.equal(paintedTrack(strokeMotion, {...layerPaint, highlight:{type:"wipe",color:0x1ea0d200}}),
    "67dff3be73ab0643b5a0dabb3b812650bdeb4f5d9c179ee89c21d4a58b146c6c");
assert.throws(() => face.exportAssTrack(trackAss, trackOptions, {glow:{color:0, opacity:2}}), /glow/);
assert.throws(() => face.exportAssTrack(trackAss, trackOptions, {end:NaN}), /nonfinite/);
const scanline = {color:0xff3ca000, width:10, softness:5};
const pulse = {type:"wipe", color:0x1ea0d200, pulse:"utopia", scanline};
assert.equal(paintedTrack(strokeMotion, {highlight:pulse}),
    "d4864931329c87a49cd4904a828ee280731dee6b2ba905141a78662b477dcc08");
assert.equal(paintedTrack(strokeMotion, {secondaryOutline:{color:0xaa966400,width:1.75},
    highlight:{...pulse,scanline:{...scanline,softness:0}}}),
    "734e32171079a4f398431fc03ebca00c97cb5b0729e26b0a0336d975c924e8fa");
assert.throws(() => face.exportAssTrack(trackAss, trackOptions,
    {highlight:{...pulse,scanline:{...scanline,width:0}}}), /scanline width/);
const markedAss = String.raw`[Events]
Format: Start, End, Effect, Text
Comment: 0:00:01.00,0:00:02.00,karaoke:source:v1:a%2Fb:verse%201:,{\k40}A
Comment: 0:00:01.00,0:00:02.00,karaoke:source:v1:other:verse:,{\k40}B
Comment: 0:00:01.00,0:00:02.00,kara:scene:v1:a%2Fb:x,kara native event follows
Dialogue: 0:00:01.00,0:00:02.00,,{\k40}C`;
const markedOptions = {size:40,track:{owner:"a/b"}};
assert.deepEqual(face.layoutAssTrack(markedAss, markedOptions).lines.map(l=>l.layout.body.text), ["A"]);
assert.throws(() => face.layoutAssTrack(markedAss + String.raw`
Comment: 0:00:01.00,0:00:02.00,karaoke:source:v1:a%2Fb:verse 1:,{\k40}D`, markedOptions), /duplicate lyric source/);
// Structured lyrics retain the authored sub-centisecond times and literal ruby delimiters.
const structuredSong = {width:640,height:360,lines:[
    {id:"verse", display:[.125,2],text:"AV",units:[{range:[0,2],repeat:true,segments:[
        {time:[.13571,.51929],reading:"a|",mode:"spill"},{time:[.82961,1.34043],reading:"v#"}]}]},
]};
const structuredLine = face.layoutTrack(structuredSong, trackOptions).lines[0];
assert.equal(structuredLine.id,"verse");
assert.equal(structuredLine.layout.body.text,"AV");
assert.deepEqual(structuredLine.layout.clocks[0].timing, [[.13571,.51929],[.82961,1.34043]]);
assert.deepEqual(structuredLine.layout.readings.map(r=>r.text), ["a|","v#"]);
const oneNote = {width:640,height:360,lines:[{id:"q",display:[1,2],text:"A",
    units:[{range:[0,1],segments:[{time:[1,1.6],reading:"rub"}]}]}]};
const chapterSong = {width:640,height:360, lines:[["verse",.2],["verse",2],["chorus",4],["verse",6]].map(([chapter,t],i)=>({
    id:String(i), chapter, display:[t,t+1], text:"a", units:[{range:[0,1],segments:[{time:[t,t+.5]}]}],
    ...(i === 3 ? {cues:[{id:"own",preset:"lamp",offset:0}]} : {})
}))};
const chapterLayout = {size:40, track:{chapterCue:"lamp", cues:{lamp:{type:"signal",shape:"petal"}}}};
const chapterLines = face.layoutTrack(chapterSong, chapterLayout).lines;
assert.deepEqual(chapterLines.map(l=>l.cuePlan?.cues[0]?.id ?? null),[null,null,"chapter","own"]);
assert.equal(chapterLines[2].cuePlan.cues[0].attached,false);
assert.equal(chapterLines[3].cuePlan.cues[0].attached,true);
assert(face.exportTrack(chapterSong,chapterLayout).length > 0);
assert.throws(()=>face.layoutTrack(chapterSong,{size:40,track:{chapterCue:"missing"}}),/chapterCue/);
const oneEvent = trackAss.split("\n").filter(l=>!l.startsWith("Comment:") && (!l.startsWith("Dialogue:") || l.includes("A|rub"))).join("\n");
assert.deepEqual(face.exportTrack(oneNote, trackOptions, {end:3}), face.exportAssTrack(oneEvent, trackOptions, {end:3}));
assert.throws(() => face.layoutTrack({...oneNote,lines:[oneNote.lines[0],oneNote.lines[0]]}, trackOptions), /duplicate/);
assert.throws(() => face.layoutTrack({...oneNote,lines:[{...oneNote.lines[0],units:[]}]},trackOptions), /cover/);
const column = face.layoutAssEvent({text: String.raw`{\k30}A(|a{\k10}#|b`,start_time:125,end_time:1000},
    {size:40,vertical:true,cellWidth:40,cellHeight:49,rubyWidth:20,rubyGap:4});
assert.deepEqual(column.body.cells.map(c=>[c.rotation,c.bounds[1]]), [[0,0],[90,49]]);
assert.deepEqual(column.readings.map(r=>[r.cells[0].bounds[0],r.cells[0].bounds[1]]), [[24,0],[24,49]]);
const mixedLine = face.layoutAssEvent({text: String.raw`{\k10}A|時`, start_time: 0, end_time: 1000},
    {size: 40, rubyFonts: [fallback]});
assert.equal(mixedLine.readings[0].cells[0].text, "時");
assert.throws(() => face.layoutAssEvent({text: "A", start_time: -1, end_time: 10}, {size: 40}), /interval/);
const image = engine.rasterFill(mixed.glyphs[1].contours);
assert(image.pixels.includes(255) && image.pixels.includes(0));
assert.deepEqual(engine.paintPath(mixed.glyphs[1].contours), engine.maskPlanes(image));
const ink = engine.paintPath(mixed.glyphs[1].contours, {border:2.5, blur:1.5, shadow:true});
assert.deepEqual(ink.map(p=>p.kind), [2,1,0]);
assert.deepEqual(ink[0].pixels, ink[1].pixels);
assert.throws(() => engine.paintPath(mixed.glyphs[1].contours, {border:-1}), /radius/);
// This small viewport contains a stroked outline with unsigned 16-bit endpoints.
// The independent FreeType bitmap includes the combined winding of all contours.
const paddingDiamond = {start:[2,75],segments:[[3,76],[2,77],[1,76]]};
const wideContours = [{start:[1,58],segments:[[4.5,51.25,70.5,74,58,34],[0,38]]},
    {start:[15,66],segments:[[0,43],[52.125,3]]},...Array(1600).fill(paddingDiamond)];
const [wideStroke] = engine.paintPath(wideContours, {border:1.5,filled:false});
assert.deepEqual([wideStroke.x,wideStroke.y,wideStroke.width,wideStroke.height],[-2,1,64,78]);
assert.equal(createHash("sha256").update(wideStroke.pixels).digest("hex"),
    "a4ebd6fd4de343cc5836f98fe33917d9421f23c0bfc5f3892f4e9ab198bd506e");
assert.throws(()=>engine.paintPath(Array(5000).fill(paddingDiamond),{border:1.5}), /FreeType outline limits/);
const [shadow, fill] = engine.maskPlanes(image, {sigma: 1.5, shadow: true});
assert.equal(shadow.kind, 2);
assert.equal(fill.kind, 0);
assert.deepEqual(shadow.pixels, fill.pixels);
assert.throws(() => engine.rasterFill(mixed.glyphs[1].contours, {pixelBudget: 1}), /pixel budget/);
fallback.close();
assert.throws(() => face.shape("A時", {size: 32, fallbacks: [fallback]}), /open face/);
// Compare the complete file with Scene.export for two top-left aligned notes
// in DejaVu Sans at 40 script pixels. The glyphs share a baseline at y=48.
const dialogue = engine.readAssText(String.raw`{\k25}A{\k25}V`);
const notes = engine.projectLyrics(dialogue.text, dialogue.timing, {start: 0.25});
const shaped = face.shape(dialogue.text, {size: 40});
const draws = shaped.glyphs.map(({x, cluster}) => {
    const timing = notes.units.find(([a, b]) => a <= cluster && cluster < b)[2][0][0];
    const glyph = face.shape(dialogue.text[cluster], {size: 40}).glyphs[0];
    const align = coordinates => coordinates.map((v, i) => i % 2 ? v + shaped.baseline : v);
    const image = engine.rasterFill(glyph.contours.map(c => ({start: align(c.start), segments: c.segments.map(align)})));
    const planes = engine.maskPlanes(image);
    return {first: timing[3], stop: timing[4], transform: [1, 0, 0, 1, 24+x, 48-shaped.baseline], planes};
});
const contours = [{start:[0,0], segments:[[26,0], [32,4,30,22,18,24], [0,18]]}];
const mark = {first:.1, stop:.8, transform:[1,0,0,1,42,26]};
const vectorScene = {width:128, height:80, end:1, sourceFps:8};
const outlineDraw = {path:{shape:"mark", color:0x71e8a800, outlineColor:0xe8880d00, border:2}};
const stretched = contour => engine.exportDraws({...vectorScene, paths:{mark:[contour]},
    draws:[{...mark, ...outlineDraw, transform:[1.3,0,.2,1,42,26]}]});
assert.deepEqual(stretched({...contours[0], closed:false}), stretched(contours[0]));
assert.throws(() => stretched({start:[0,0],segments:[]}), /empty path contour/);
const vector = engine.exportDraws({...vectorScene, paths:{mark:contours}, draws:[{...mark,...outlineDraw}]});
const planes = engine.paintPath(contours,{border:2}).map(p=>({...p,color:p.kind === 1 ? 0xe8880d00 : 0x71e8a800}));
assert.deepEqual(vector, engine.exportDraws({...vectorScene,draws:[{...mark,planes}]}));
assert.throws(() => engine.exportDraws({...vectorScene,draws:[{...mark,...outlineDraw}]}), /unknown vector path/);
const translatedMark = engine.exportDraws({...vectorScene, paths:{mark:contours},
    draws:[{group:{base:{position:[10,12]},draws:[{group:{base:{position:[-4,2]},draws:[{...mark,...outlineDraw}]}}]}}]});
assert.deepEqual(translatedMark,engine.exportDraws({...vectorScene, paths:{mark:contours},
    draws:[{...mark, transform:[1,0,0,1,48,40], ...outlineDraw}]}));
const sharedLayer = {base:{position:[2,7]},calls:[{effect:"Jump",channels:["position"],
    parameters:[7,Math.PI],start:.2,duration:.4}]};
const sharedChild = {first:0,stop:1,planes,transform:[1,0,0,1,18,28]};
assert.deepEqual(engine.exportDraws({...vectorScene,draws:[{group:{...sharedLayer,draws:[sharedChild]}}]}),
    engine.exportDraws({...vectorScene,draws:[{...sharedChild,transform:[1,0,0,1,0,0],
        motion:{type:"layers",layers:[sharedLayer,{base:{position:[18,28]}}]}}]}));
assert.throws(()=>engine.exportDraws({...vectorScene, draws:[{group:{first:1,stop:0,draws:[]}}]}), /group lifetime/);
const childGroup = {draws:[sharedChild], base:{position:[2,7]}};
assert.deepEqual(engine.exportDraws({...vectorScene, draws:[{group:childGroup}]}),
    engine.exportDraws({...vectorScene, draws:[{group:{base:childGroup.base, draws:childGroup.draws}}]}));
for (const entry of [{group:childGroup, ...mark}, {...mark, group:childGroup}, {...mark, track:{}}]) {
    assert.throws(() => engine.exportDraws({...vectorScene, draws:[entry]}), /cannot also contain draw/);
}
// The same declarations capture each layer's incoming pose, including a color
// tween still in progress and a released fade that has already ended.
const captureCalls = [
    {effect:"FadeOut", channels:["opacity"], start:0, duration:.125, hold:false},
    {effect:"Tween", channels:["position","fill"], parameters:[16, 6, 255, 0, 0], start:0, duration:1},
    {effect:"FadeOut", channels:["opacity"], start:.5, duration:.25, captureAtStart:true},
];
const captureBases = [{position:[4, 2], fill:[0, 0, 1]}, {position:[8, 4], fill:[0, 1, 0], opacity:.8}];
const captureLayers = [{base:captureBases[0], calls:captureCalls}, {base:captureBases[1], callsFrom:0}];
const explicitCaptures = [{position:[10, 4], fill:[128/255, 0, 128/255]},
    {position:[12, 5], fill:[128/255, 128/255, 0], opacity:.8}];
const explicitLayers = captureBases.map((base, i) => ({base, calls:[...captureCalls.slice(0, 2),
    {...captureCalls[2], captureAtStart:false, captured:explicitCaptures[i]}]}));
function capturedHook(motionLayers) {
    return engine.exportDraws({...vectorScene, paths:{mark:contours}, motionLayers,
        draws:[0,1].map(i => ({...mark,...outlineDraw, layerRefs:[i]}))});
}
assert.deepEqual(capturedHook(captureLayers), capturedHook(explicitLayers));
assert.deepEqual(capturedHook([{base:captureBases[0],calls:captureCalls},{baseFrom:0,callsFrom:0}]),
    capturedHook([0, 1].map(() => explicitLayers[0])));
assert.throws(() => capturedHook([{baseFrom:0}, {}]), /earlier motion layer/);
assert.throws(() => capturedHook([{base:{}}, {baseFrom:0, base:{}}]), /both base/);
assert.throws(() => capturedHook([{callsFrom:1}, {calls:[]}]), /earlier motion layer/);
assert.throws(() => capturedHook([{callsFrom:0, calls:[]}]), /both calls/);
assert.throws(() => capturedHook([{calls:[{...captureCalls[2], captureBase:true}]}]), /conflicting capture/);
// Author in local seconds and reuse the motion independently of each layer's clock and pose.
{
    const animations = [{type:"tween",target:{fill:0xff0000,position:[16,6]}}, {type:"fadeOut"}];
    const scene = (motionLayers, extra = {}) => ({...vectorScene, paths:{mark:contours}, motionLayers,
        definitions:{animations}, draws:[0,1].map(i => ({...mark,...outlineDraw, layerRefs:[i]})), ...extra});
    const timeline = {origin:.25, clips:[
        {motionRef:1,at:.25,duration:.25}, {motionRef:1,at:-.25,duration:.125,hold:false},
        {motionRef:0,at:-.25,duration:1},
    ]};
    const layers = [{base:captureBases[0], timeline},{base:captureBases[1],callsFrom:0}];
    const expected = captureBases.map(base => ({base, calls:captureCalls.map((c,i) =>
        i === 1 ? {...c, captureAtStart:true} : c)}));
    assert.deepEqual(engine.exportDraws(scene(layers)), capturedHook(expected));
    const local = (layer) => scene([], {draws:[{...mark,...outlineDraw,motion:{type:"layers", layers:[layer]}}]});
    assert.deepEqual(engine.exportDraws(local(layers[0])), engine.exportDraws(local(expected[0])));
    const composed = {origin:.25, clips:[{at:-.1, duration:.8, compose:true, motion:{type:"jump",height:6}},
        {at:0,duration:.5,motion:{type:"slide",offset:[5,8],entering:true},curve:"smooth"},
        {at:-.2,duration:1,compose:true,motion:{type:"transform",opacity:.75}}]};
    const calls = [
        {start:.25,duration:.5,effect:"Slide",channels:["position","opacity"],parameters:[5,8,1,1],curve:"smooth"},
        {start:.25-.1,duration:.8,effect:"Jump",channels:["position"],parameters:[6,Math.PI]},
        {start:.25-.2,duration:1,effect:"Translation",channels:["opacity"],parameters:[0,0,0,0,1,1,0,.75]},
    ];
    delete composed.clips[1].curve; // Slide supplies smooth easing.
    assert.deepEqual(engine.motionProgram({type:"curveIn"}).parameters,[0,0,-40,24,20,-36,.85,-12]);
    assert.deepEqual(engine.motionProgram({type:"scalePulse"}).parameters,[0,0,1.1,.5]);
    const nested = (layer) => scene([], {draws:[{group:{...layer,draws:[{...mark,...outlineDraw}]}}]});
    assert.deepEqual(engine.exportDraws(nested({timeline:composed})),engine.exportDraws(nested({calls})));
    assert.deepEqual(engine.motionProgram(animations[0]),{effect:"Tween",options:65,parameters:[16,6,255,0,0],channels:["position","fill"]});
    assert.deepEqual(engine.motionProgram({type:"transform",parentPivot:true,rotation:0,scale:{note:.5,duration:1,exponent:2}}),
        {effect:"Transform",options:2,parameters:[0,0,0,0,1,1,0,1,.5,1,2],channels:["position","scale","rotation"]});
    assert.throws(() => engine.exportDraws(local({timeline,calls:[]})), /both timeline and calls/);
    assert.throws(() => engine.exportDraws(local({timeline:{clips:[{at:0,duration:1,motionRef:4}]}})), /animation definition index/);
    assert.throws(() => engine.motionProgram({type:"tween",target:{faceOpacity:1}}), /unknown field/);
}
// Compare frozen relative pivots and nonlinear travel to explicit snapshots.
for (const [effect, parameters, options, captured, curve] of [
    ["Transform", [2,4,1,2,2,3,0,.5], 0, {position:[7,12],scale:[2,3],opacity:.5}],
    ["Transform", [2,4,1,2,2,3,0,.5], 1, {position:[3,0],scale:[2,3],opacity:.5}],
    ["Transform", [0,0,0,0,1,1,0,1,.25,.5,1], 3, {position:[4,6],scale:[1.1,1.1]}],
    ["DriftOut", [2,4,8,16,.5,1], 0, {position:[8.5,15],scale:[.75,.75],opacity:.5}],
    ["CurveIn", [0,0,4,8,8,4,.5,20], 0, {position:[9,10],scale:[.75,.75],rotation:10,opacity:.5}],
    ["AffineTween", [3,0,0,5,8,10,.5,0,0], 0, {position:[5,7],scale:[1.5,2],opacity:.875}, "easeIn"],
]) {
    const call = {effect, parameters, options, curve, start:0, duration:1, channels:["position","scale","skew","rotation","opacity"]};
    const freeze = {effect:"FadeOut", channels:["opacity"], start:.5, duration:.5};
    const layer = {base:{position:[4,6]}, calls:[call,{...freeze, captureAtStart:true}]};
    assert.deepEqual(capturedHook([layer,layer]), capturedHook([0,1].map(() => ({
        ...layer, calls:[call,{...freeze,captured}]}))), effect);
}
// A later border tween captures the width of a moving stretch contour.
for (const [entering, border] of [[1, 3.8], [0, 4.4]]) {
    const halo = {effect:"stretch_halo", parameters:[0,0,entering,4], channels:["border"], start:0, duration:1};
    const tween = {effect:"Tween", parameters:[1], channels:["border"], start:.5, duration:.5};
    const layer = capture => ({calls:[halo, {...tween, ...capture}]});
    assert.deepEqual(capturedHook([0,1].map(() => layer({captureAtStart:true}))),
        capturedHook([0,1].map(() => layer({captured:{border}}))));
}
const song = engine.exportDraws({width: 128, height: 80, start: 0, end: 1, sourceFps: 8, draws});
assert.equal(createHash("sha256").update(song).digest("hex"), "92c30e680d1edfe370fdfc9675bca21e65f97e3d6261bfce9c7208c9e0c5a912");
assert.throws(() => engine.exportDraws({width: 128, height: 80, end: 1, draws, maxBytes: 32}), /budget/);
// Scene.export reference at 32 fps. The first note travels and fades along
// a two-stage curve, the second stretches in its translated parent group.
const animated = draws.map((draw, i) => ({...draw, motion: i === 0 ? {
    type: "tween", opacity: .3, curve: [[0, 0], [.5, .8], [1, 1]],
    transform: [1, 0, 0, 1, draw.transform[4] + 20, draw.transform[5] + 6],
} : {type: "glyph", effect: "stretch", parameters: [8, 15, 1]}}));
const animatedSong = engine.exportDraws({width: 128, height: 80, end: 1, sourceFps: 32, draws: animated});
assert.equal(createHash("sha256").update(animatedSong).digest("hex"), "1498aa38e957a5e756e06c0ae249892632a0fd2a302998e424248ea1b8dc2286");
const tint = "fn shade(m: vec4<f32>, c: KaraPaintContext, tint: vec3<f32>, k: f32) -> vec4<f32> { return vec4<f32>(mix(m.rgb, tint, k), m.a); }";
// Use the Python export's shader namespace for byte-for-byte comparison.
const tintId = "91f89834be92a5c9d327f05a";
const materials = {[tintId]: {wgsl: tint}};
const painted = animated.map(draw => ({...draw, materials: [{program: tintId,
    arguments: [[.2, .6, 1], {keys: [[0, 0], [.125, .75], [.125, 1], [.25, .25]]}]}]}));
const paintedSong = engine.exportDraws({width: 128, height: 80, end: 1, sourceFps: 32, materials, draws: painted});
assert.equal(createHash("sha256").update(paintedSong).digest("hex"), "6fd40dd93e117fe7a2521a3c0f1b9feb20e1414302f3769db7dab5e5ef19e42e");
assert.throws(() => engine.exportDraws({width:128, height:80, end:1, draws:painted}), /unknown material program/);
{
    const canvas = {width: 128, height: 80, end: 1, sourceFps: 32, materials};
    const a = {...canvas, draws: [painted[0], painted[1]]};
    const b = {...canvas, draws: [draws[0]]};
    const empty = new TextEncoder().encode(JSON.stringify({...canvas, draws: []}));
    const packed = engine.composeSceneFragments([empty, engine.composeSceneFragments([a]), b], [1,2,1]);
    const flat = {...canvas, draws: [painted[0], draws[0], painted[1]]};
    assert.deepEqual(engine.exportDraws(packed), engine.exportDraws(flat));
    const positioned = engine.composeSceneFragments([empty, a, b], {positions: [[], [0, 0xffffffff], [0]]});
    assert.deepEqual(engine.exportDraws(positioned), engine.exportDraws(flat));
    assert.throws(() => engine.exportDraws(engine.composeSceneFragments([a], {positions: [[3, 1]]})), /nondecreasing/);
    assert.throws(() => engine.exportDraws(engine.composeSceneFragments([a], {positions: [[3]]})), /every expanded draw/);
    assert.throws(() => engine.composeSceneFragments([a], {positions: []}), /one position table/);
    assert.throws(() => engine.composeSceneFragments([a], {positions: [[2 ** 32]]}), /painter position/);
    const left = engine.prepareDraws(packed), right = engine.prepareDraws(flat);
    assert.deepEqual(left.exportHook({start: .125, end: .875}), right.exportHook({start: .125, end: .875}));
    left.close(); right.close();
    assert.deepEqual(engine.sceneResources(packed), engine.sceneResources(flat));
    assert.throws(() => engine.exportDraws(engine.composeSceneFragments([a, b], [0,1])), /consume every draw/);
    assert.throws(() => engine.exportDraws(engine.composeSceneFragments([a, b], [1,1,0])), /fragment draw order/);
    assert.throws(() => engine.composeSceneFragments([a, b], [-1]), /fragment draw order/);
    assert.throws(() => engine.prepareDraws(packed.subarray(0, packed.length - 1)), /truncated/);
}
const sharedShape = {rectangle:[12, 9], color:0xffffff00};
const sharedClip = {bounds:[0, 0, 10, 8], space:"local"};
const sharedMaterial = painted[0].materials[0];
const commonDraw = {first:0, stop:1, transform:[1,0,0,1,15,8]};
{
    const catalog = engine.createVectorShapes();
    const paint = {color: 0xff883300, outlineColor: 0x22446600, border: 1.5, blur: .25,
        shadow: [1, 2], shadowColor: 20, filled: true, scaleBorder: true, faceOpacity: .75};
    const face = {shape: "字", ...paint};
    const side = {...face, side: {offset: [-2, 1], color: 0x10305000, backColor: 0}};
    const other = {...face, shape: "ruby"};
    assert.equal(catalog.add(side), 0);
    const first = catalog.packed();
    assert.equal(catalog.add(face), 1);
    assert.equal(catalog.add({...other}), 2);
    assert.equal(catalog.add({...side}), 0);
    assert.equal(catalog.add({...face, solidBacking: false}), 1);
    assert.throws(() => catalog.add({shape: "字", shadow: [1]}));
    const packed = catalog.packed();
    const named = catalog.named();
    catalog.close();
    catalog.close();
    assert.throws(() => catalog.add(face), /closed/);
    assert.deepEqual(named.map(p => p.shape), ["字", "字", "ruby"]);
    assert.equal(named[0].side.backColor, 0);
    const contour = [{start: [0, 0], segments: [[9, 0], [9, 7], [0, 7]], closed: true}];
    const base = {width: 64, height: 48, end: 1, paths: {"字": contour, ruby: contour},
        definitions: {shapes: [sharedShape]}, draws: [0, 1, 2, 3].map(shapeRef => ({...commonDraw, shapeRef}))};
    const expected = engine.exportDraws({...base, definitions: {shapes: [sharedShape, side, face, other]}});
    assert.deepEqual(engine.exportDraws({...base, vectorShapeData: packed}), expected);
    assert.deepEqual(engine.exportDraws({...base, definitions: {shapes: [sharedShape, ...named]}}), expected);
    assert.deepEqual(engine.exportDraws({...base, draws: [base.draws[1]], vectorShapeData: first}),
        engine.exportDraws({...base, draws: [base.draws[1]], definitions: {shapes: [sharedShape, side]}}));
    const bad = packed.slice();
    new DataView(bad.buffer).setUint32(bad.length - 4, 99, true);
    assert.throws(() => engine.prepareDraws({...base, vectorShapeData: bad}), /appearance index/);
    assert.throws(() => engine.prepareDraws({...base, vectorShapeData: packed.subarray(0, 7)}), /truncated/);
    assert.throws(() => engine.prepareDraws({...base, vectorShapeData: []}), /packed vector shape bytes/);
}
const referencedScene = {width:128,height:80,end:1,materials,
    definitions:{shapes:[sharedShape], clips:[sharedClip], materialClips:[sharedMaterial]},
    draws:[{group:{draws:[{...commonDraw,shapeRef:0,clipRef:0,materialRefs:[0,0]}]}}]};
assert.deepEqual(engine.exportDraws(referencedScene), engine.exportDraws({...referencedScene,
    draws:[{...commonDraw,path:sharedShape,clip:sharedClip,materials:[sharedMaterial,sharedMaterial]}]}));
{
    const keys = [[0, 2],[.25, 7],[.25, 3],[1, 11]];
    const packed = new Uint8Array(16 * (keys.length + 1));
    const view = new DataView(packed.buffer);
    [[0,0],...keys].flat().forEach((v,i) => view.setFloat64(i*8,v,true));
    const front = {trackRange:[1,keys.length]}, inline = {keys};
    const rgb = n => [16,8,0].map(shift => (n >> shift & 255)/255);
    const accent = {input:"accent", value:[1,.5,0]};
    const strength = {input:"strength",value:.75};
    const presets = [
        ["glow_mix", {glowMix:{front,axis:[1,.2],origin:3,sigma:2,colors:[0x80e01a,0],alphas:[.75,.5]}},
            [inline,[1,.2],3,2,rgb(0x80e01a),rgb(0),[.75,.5]], "all"],
        ["scanline", {scanline:{front,inverseScale:front,axis:[1,.1],origin:2,color:accent,width:6,softness:3,
            rows:[2,14],strength,overlay:0}}, [inline,inline,[1,.1],2,accent,6,3,[2,14],strength,0], "all"],
        ["wipe_tint", {wipeTint:{front,axis:[-1,0],waiting:0x1249ff,feather:1.5}},
            [inline,[-1,0],rgb(0x1249ff),1.5], "fill"],
    ];
    const apply = (clip, table = {}) => ({...referencedScene,...table,
        definitions:{...referencedScene.definitions,materialClips:[clip]}});
    for(const [program,lyricPaint,args,target] of presets) {
        const expected = engine.exportDraws(apply({program,arguments:args,target,start:.1,duration:.75}));
        const clip = {lyricPaint,start:.1,duration:.75};
        assert.deepEqual(engine.exportDraws(apply(clip,{paintKeys:[[0,0],...keys]})),expected);
        const held = engine.prepareDraws(apply(clip,{paintKeyData:packed.slice()}));
        try { assert.deepEqual(held.exportHook(),expected); } finally { held.close(); }
    }
    const clip = {lyricPaint:presets[0][1]};
    assert.throws(() => engine.exportDraws(apply(clip)),/outside paint key table/);
    assert.throws(() => engine.exportDraws(apply(clip,{paintKeyData:packed.subarray(1)})),/float64 paint key pairs/);
    assert.throws(() => engine.exportDraws(apply(clip,{paintKeyData:packed,paintKeys:[]})),/single paint key table/);
    assert.throws(() => engine.exportDraws(apply({...clip,arguments:[]})),/own arguments/);
    assert.throws(() => engine.exportDraws(apply({lyricPaint:{wipeTint:{front:0,axis:[1,0],waiting:0x1000000,feather:0}}})),/24-bit/);
}
// Packed instances can straddle a named group and share its painter-order gap.
{
    const scene = {...referencedScene, motionLayers:bandCanvas.motionLayers,
        definitions:{...referencedScene.definitions, layerStacks:[[0]]}};
    const instance = {shapeRef:0, first:.125, stop:.875, clockStart:0, layerStack:[0,2], clipRef:0, materialRefs:[0,0]};
    const record = at => {
        const bytes = new Uint8Array(56), view = new DataView(bytes.buffer);
        [at,0,2,0,0,2].forEach((n,i) => view.setUint32(i*4,n,true));
        [.125,.875,0].forEach((n,i) => view.setFloat64(24+i*8,n,true));
        return bytes;
    };
    const packed = (...positions) => new Uint8Array(positions.flatMap(at => Array.from(record(at))));
    assert.deepEqual(engine.exportDraws({...scene,shapeDrawData:packed(0,0,1)}),
        engine.exportDraws({...scene,draws:[instance,instance,...scene.draws,instance]}));
    assert.throws(() => engine.prepareDraws({...scene,shapeDrawData:packed(1,0)}), /ordered/);
    assert.throws(() => engine.exportDraws({...scene,shapeDrawData:packed(2)}), /position/);
    assert.throws(() => engine.exportDraws({...scene,shapeDrawData:record(0).subarray(0,55)}), /truncated/);
    const invalid = record(0);
    new DataView(invalid.buffer).setUint32(4,1,true);
    assert.throws(() => engine.exportDraws({...scene,shapeDrawData:invalid}), /shape index/);
}
const stripPath = [[.25, 2, .5], [.5, 7, 1], [.75, 12, .5]];
const split = engine.scanlineStrips(stripPath, {width:5, rows:[2,9], sides:true,
    sameCoverage:false, samePaint:false});
assert.deepEqual(split.map(s => [s.interval, s.sungPaint, s.sungHost]),
    [[[-2.5,0],true,true], [[0,2.5],false,false]]);
const hard = engine.scanlineStrips(stripPath, {width:5, rows:[2,9]});
assert.equal(hard.length,1);
const binaryClip = hard[0].clip;
const readable = [[.25,[0,2,0,9]],[.25,[.75,2,3.25,9]],[.5,[4.5,2,9.5,9]],
    [.75,[10.75,2,13.25,9]],[.75,[0,2,0,9]]];
for(const time of [.25,.75,.125,.375,1,.5]) for(const before of [false,true]){
    assert.deepEqual(engine.rectangleAt(binaryClip.keyData,time,{before}), engine.rectangleAt(readable,time,{before}));
}
const usingClip = clip => ({...referencedScene,definitions:{...referencedScene.definitions,clips:[clip]}});
assert.deepEqual(engine.exportDraws(usingClip(binaryClip)),engine.exportDraws(usingClip({...sharedClip,
    bounds:binaryClip.bounds, keys:readable})));
const sampleEdited = (edit,t,before=false) => engine.rectangleAt(engine.editRectangle(binaryClip.keyData,edit),t,{before});
assert.deepEqual(sampleEdited({type:"release",time:.5},.5),[-65536,-65536,65536,65536]);
assert.deepEqual(sampleEdited({type:"release",time:.5},.5,true),[4.5,2,9.5,9]);
assert.deepEqual(sampleEdited({type:"rows",top:3,bottom:7},.5),[4.5,3,9.5,7]);
assert.deepEqual(sampleEdited({type:"trimEnd",time:.375},1),engine.rectangleAt(readable,.375));
assert.deepEqual(sampleEdited({type:"outside",left:true,offset:0,paths:[[[.4,6,1],[.5,8,1]]]},.5,true),[4.5,2,8,9]);
assert.throws(()=>engine.exportDraws(usingClip({...binaryClip,keys:readable})), /single key source/);
assert.throws(()=>engine.exportDraws(usingClip({...binaryClip,keyData:new Uint8Array(39)})), /rectangle track length/);
const materialClocks = [{first:0, stop:1}, {first:.25, stop:1}, {first:.25, stop:.75}, {first:.5, stop:.75, clockStart:.25}];
assert.deepEqual(engine.exportDraws({...referencedScene, draws:materialClocks.map(clock =>
    ({...commonDraw,...clock,shapeRef:0,materialRefs:[0]}))}),
    engine.exportDraws({...referencedScene, draws:materialClocks.map(clock =>
        ({...commonDraw,...clock,path:sharedShape,materials:[sharedMaterial]}))}));
for (const [draw, error] of [[{shapeRef:1}, /shape index/], [{clipRef:2}, /clip index/],
        [{materialRefs:[1]}, /material clip index/], [{shapeRef:0,path:sharedShape}, /either a shape/],
        [{clipRef:0,clip:sharedClip}, /either clip/], [{materialRefs:[0], materials:[sharedMaterial]}, /either materials/]]) {
    assert.throws(() => engine.exportDraws({...referencedScene, draws:[{...commonDraw,...draw}]}),error);
}
const paintInputs = (strength, input = "strength") => [{input:"tint", value:[1, .25, 0]},
    {input, value:strength, control:{bounds:[0, 1]}}];
const namedScene = (args, secondArgs = args) => ({
    width:128, height:80, end:1, sourceFps:32, materials,
    draws: animated.map((d, i) => ({...d, materials:[{program:tintId, arguments:i ? secondArgs : args}]})),
});
const withInputs = namedScene(paintInputs(.35));
const namedResources = engine.sceneResources(withInputs);
compareResources(engine.exportDraws(withInputs), namedResources);
assert.deepEqual(namedResources.metadata.parameters.strength, {
    kind:"float", uniforms:["kara_input_strength_0"], default:[.35], control:{bounds:[0,1]},
});
assert.equal(namedResources.metadata.parameters.tint.kind, "color");
const brighter = engine.sceneResources(namedScene(paintInputs(.8)));
assert.equal(brighter.shader, namedResources.shader);
assert.deepEqual(brighter.data, namedResources.data);
assert.throws(() => engine.sceneResources(namedScene(paintInputs(.8), paintInputs(.2))), /conflicting paint input/);
const clip = {bounds: [0, 0, 30, 50], space: "local", keys: [
    [0, [0, 0, 0, 50]], [.0625, [0, 0, 0, 50]], [.125, [0, 0, 8, 50]],
    [.125, [0, 0, 18, 50]], [.25, [0, 0, 30, 50]],
]};
const clippedSong = engine.exportDraws({width: 128, height: 80, end: 1, sourceFps: 32,
    materials, draws: painted.map(draw => ({...draw, clip}))});
assert.equal(createHash("sha256").update(clippedSong).digest("hex"), "5a92ec4443d2649a88425d8d78397cdd59bb72f47df5c181f2ead96c868e4861");
const textDraws = painted.map(({planes: _planes, ...draw}, index) => ({...draw, clip,
    text: {value: dialogue.text[index], size: 40, alignment: 7}}));
const textSong = engine.exportDraws({width: 128, height: 80, end: 1, sourceFps: 32,
    materials, draws: textDraws, fonts: [face]});
assert.deepEqual(textSong, clippedSong);
const layered = textDraws.map(draw => ({...draw, motion: {type: "layers", layers: [{calls: [
    {effect: "Jump", channels: ["position"], parameters: [8, Math.PI], start: draw.first, duration: .25},
    {effect: "FadeOut", channels: ["opacity"], start: draw.first, duration: .25},
]}]}}));
const layeredSong = engine.exportDraws({width: 128, height: 80, end: 1, sourceFps: 32,
    materials, draws: layered, fonts: [face]});
assert.equal(createHash("sha256").update(layeredSong).digest("hex"), "abea1bf8d7ab6ec6e2c848a6f05d2c66dfbc163aa9ae9295310cc30a70a73c7d");
assert.throws(() => engine.exportDraws({width:128, height:80, end:1, draws:textDraws, materials}), /font stack/);
function invalidMotion(motion) {
    return () => engine.exportDraws({width: 128, height: 80, end: 1, draws: [{...draws[0], motion}]});
}
assert.throws(invalidMotion({type: "tween", curve: [[0, 0], [.5, 1], [.4, 1], [1, 1]]}), /piecewise/);
assert.throws(invalidMotion({type: "glyph", effect: "stretch", parameters: []}), /parameters/);
assert.throws(invalidMotion({type: "tween", duration: 0}), /duration/);
const curvePath = [{start:[2.125,3], segments:[[8,2], [12,4,7,16,2,8]]}];
const binaryRecipe = {width:128, height:80, end:1, paths:{a:curvePath, b:curvePath},
    draws:[...draws, ...["a", "b"].map(shape => ({first:0, stop:1, path:{shape}}))]};
const curveHook = engine.exportDraws(binaryRecipe);
const packedCurve = engine.packPath(curvePath);
const paddedCurve = new Uint8Array(packedCurve.length + 11);
paddedCurve.set(packedCurve, 3);
binaryRecipe.paths.a = paddedCurve.subarray(3, 3 + packedCurve.length);
assert.deepEqual(engine.exportDraws(binaryRecipe), curveHook);
binaryRecipe.paths.b = packedCurve;
const binarySnapshot = engine.prepareDraws(binaryRecipe);
packedCurve.fill(0);
paddedCurve.fill(0);
assert.deepEqual(binarySnapshot.exportHook(), curveHook);
binarySnapshot.close();
assert.throws(() => engine.exportDraws(binaryRecipe), /empty path contour/);
const snapshotRecipe = {width:128, height:80, end:1, sourceFps:32, fonts:[face], materials,
    draws:[...layered, ...draws]};
const windows = [{start:.125, end:.65, overlay:true}, {start:.5, end:.85, sourceFps:8}, {}];
const expectedWindows = windows.map(settings => {
    const window = {...snapshotRecipe, ...settings};
    return [engine.exportDraws(window), engine.sceneResources(window)];
});
const snapshot = engine.prepareDraws(snapshotRecipe);
const trackJson = new TextEncoder().encode(JSON.stringify({...savedCanvas, draws:[trackLayer]}));
const preparedTrack = engine.prepareSceneJson(trackJson, [face]);
trackJson.fill(0);
face.close();
snapshotRecipe.draws.length = 0;
draws[0].planes[0].pixels.fill(0);
assert.deepEqual(preparedTrack.exportHook(), trackHook);
preparedTrack.close();
assert.throws(() => snapshot.exportHook({end:0}), /clock/);
assert.throws(() => snapshot.exportHook({maxBytes:32}), /budget/);
for (const index of [1, 0, 2, 1]) {
    assert.deepEqual(snapshot.exportHook(windows[index]), expectedWindows[index][0]);
    assert.deepEqual(snapshot.resources(windows[index]), expectedWindows[index][1]);
}
assert.throws(() => snapshot.exportHook({get end() { snapshot.close(); return 1; }}), /closed/);
snapshot.close();
assert.throws(() => snapshot.resources(), /closed/);
assert.throws(() => face.shape("A", {size: 32}), /closed/);
assert.throws(() => face.missingCodePoints("A"), /closed/);
assert.throws(() => engine.openFont(new Uint8Array(10)), /unsupported/);
const ass = "\ufeff[Events]\r\nFormat: Name, Text\r\nDialogue: singer,字,🙂";
assert.deepEqual(engine.parseAss(ass).records[2], ["dialogue", {Name: "singer", Text: "字,🙂"}]);
const typed = engine.parseDocument("[Script Info]\nPlayResY: 1024\n[Events]\nFormat: Start, End, Name, integer, Text\n" +
    "Dialogue: ０:００:０１.２５,99999999999999:00:00.00, singer ,custom,  word, comma ");
assert.deepEqual([typed.meta.res_x, typed.meta.res_y], [1280, 1024]);
const event = typed.records.at(-1);
assert.equal(event.start_time, 1250);
assert.equal(event.end_time, 99999999999999n * 3600000n);
assert.equal(event.actor, "singer");
assert.equal(event.fields.integer, "custom");
assert.equal(event.text, "  word, comma ");
assert.equal(event.style, "Default");
const created = engine.createDocument({width: 192, height: 100, styles: [{name:"Lead", italic:true}]});
assert.deepEqual([created.meta.res_x, created.meta.res_y, created.records.find(r => r.kind === "style").name], [192,100,"Lead"]);
assert.throws(() => engine.createDocument({styles: [{}, {}]}), /duplicate document style/);
event.actor = "choir";
event.comment = true;
assert.ok(engine.serializeDocument(typed).endsWith("Comment: 0:00:01.25,99999999999999:00:00.00,choir,custom,  word, comma \n"));
const customColumns = "[V4+ Styles]\nFormat: 42, Fontsize, 2, Bold, ScaleX\nStyle: x,0.000001,y,0,100\n";
const edited = engine.parseDocument(customColumns);
edited.records.at(-1).bold = true;
assert.equal(engine.serializeDocument(edited), customColumns.replace("0.000001,y,0", "1e-06,y,-1"));
assert.equal(engine.serializeDocument({records:[{kind:"dialogue", text:"字"}]}),
    "Dialogue: 0,0:00:00.00,0:00:00.00,Default,,0,0,0,,字\n");
assert.equal(engine.formatAssTime(event.end_time), "99999999999999:00:00.00");
assert.equal(engine.formatAssTime(1257.9), "0:00:01.25");
assert.deepEqual(engine.assTokens("🙂{\\k20}字\\N"), [
    [0, "🙂", "🙂"], [1, "{\\k20}", null], [7, "字\\N", "字\n"],
]);
const annotated = engine.readAssText(String.raw`{\c&HFF&\kf２５}春{kara:v1 cue id='A B' preset=go}|は{\k10}#|る`);
assert.deepEqual(annotated.timing, [{offset: 0, kind: "kf", seconds: .25}, {offset: 3, kind: "k", seconds: .1}]);
assert.deepEqual(annotated.runs[0], ["春", 0, 1, "Default", [255, null, null, null]]);
const projected = engine.projectLyrics(annotated.text, annotated.timing, {cues: annotated.cues});
assert.deepEqual(projected.cues, [1]);
assert.equal(projected.units[0][2].length, 2);
assert.equal(engine.readAssText(String.raw`{\p1}m 0 0{\p0\k10}字`, {lyricsOnly: true}).text, "字");
const lyric = engine.projectLyrics("🌸｜は＃|！な", [{offset: 0, seconds: .5}, {offset: 3, seconds: .25}],
    {start: 1, cues: [{id: "end", offset: 7}]});
assert.deepEqual(lyric, {slices: [[0, 1, 0, 1]], cues: [1], units: [[0, 1, [
    [[0, 0, 3, 1, 1.5], [2, 3, "join"]], [[1, 3, 7, 1.5, 1.75], [6, 7, "break"]],
]]]});
assert.throws(() => engine.projectLyrics("A|abc", [{offset: 0, seconds: .1}],
    {cues: [{id: "hidden", offset: 3}]}), /inside ruby/);
const clips = [
    {start: 0, duration: 2, channels: ["opacity"], sample: (s, p) => ({...s, opacity: 1 - p})},
    {start: .5, duration: 1, channels: ["rotation"], sample: (s, p) => ({...s, rotation: p * s.opacity})},
];
engine.validateClips(clips);
assert.throws(() => engine.validateClips([clips[0], clips[0]]), /overlapping/);
assert.deepEqual(engine.evaluateClips({rotation: 0, opacity: 1}, clips, 1), {opacity: .5, rotation: .375});
assert.deepEqual(engine.interpolateState({fill:[20, 10, 255]}, {fill:[100, 4, 23], rotation:4}, 3),
    {fill:[255, 0, 0], rotation:12});
assert.throws(() => engine.interpolateState({}, {opacity:0}, 2), /sampled visual state/);
const sampleTimeline = engine.prepareTimeline([
    {start: 0, duration: 1, target: {fill: [3, 4, 13], shadow: [4, 6], opacity: .5}},
    {start: .25, duration: .5, target: {blur: 4, border: 2, face_opacity: 0, scale: [3, 5], skew: [1, -1], rotation: 60}},
    {start: .5, duration: 1, type: "jump", height: 4, hold: false},
    {start: .75, duration: 1, type: "slide", offset: [4, 8], entering: false, compose: true, hold: false},
]);
const timelineBase = {position: [4, 10], fill: [2, 3, 10], shadow_opacity: .27};
assert.equal(sampleTimeline(timelineBase, -1), timelineBase);
assert.deepEqual(sampleTimeline(timelineBase, 2).position, timelineBase.position);
assert.deepEqual(sampleTimeline(timelineBase, .5), {...timelineBase, fill: [2, 4, 12], shadow: [2, 3],
    opacity: .75, blur: 2, border: 1, face_opacity: .5, scale: [2, 3], skew: [.5, -.5], rotation: 30});
assert.deepEqual(sampleTimeline(timelineBase, 1).position, [4.625, 7.25]);
assert.equal(sampleTimeline(timelineBase, 1).opacity, .421875);
assert.deepEqual(sampleTimeline(timelineBase, 1.75), sampleTimeline(timelineBase, 2));
assert.throws(() => engine.prepareTimeline([{type:"fadeIn", start: 0, duration: 1},
    {type:"fadeOut", start: .5, duration: 2}]), /overlapping/);
const badTimeline = engine.prepareTimeline([{start: 2, duration: 1, target: {border: -1}}]);
assert.equal(badTimeline(timelineBase, 1), timelineBase);
assert.throws(() => badTimeline(timelineBase, 3), /sampled visual state/);
const graph = engine.planScene([
    {id: "group", lifetime: [2, 5]}, {id: "leaf", parent: "group", lifetime: [0, 9], dependencies: ["target"]},
    {id: "target", lifetime: [0, 9]},
]);
assert.deepEqual([...graph.order], [0, 2, 1]);
assert.deepEqual([...graph.windows], [2, 5, 2, 5, 0, 9]);
assert.throws(() => engine.planScene([{id: "a", lifetime: [1, 2], dependencies: ["a"]}]), /cycle/);
{
    const huge = 1n << 90n;
    const names = ["雪\0", "雪", "\ud800", "\ufffd", "🎵", ""];
    const named = engine.prepareSceneBranch(names.map(id => ({id, lifetime:[0, 1]})));
    const reader = engine.prepareSceneBranch([{id:"lookup", lifetime:[0, 1], dependencies:names}]);
    assert.deepEqual([...engine.joinSceneBranches([reader, named]).order], [1,2,3,4,5,6,0]);
    const duplicate = engine.prepareSceneBranch([{id:"雪\0", kind:"dialogue", lifetime:[0,1]}]);
    assert.throws(() => engine.joinSceneBranches([duplicate, named]), /duplicate object identity/);
    assert.throws(() => engine.joinSceneBranches([reader, duplicate]), /missing visual dependency/);
    const opaque = {};
    const host = engine.prepareSceneBranch([{id:opaque, lifetime:[0,1]}, {id:42, lifetime:[0,1], dependencies:[opaque, "雪"]}]);
    assert.equal(engine.joinSceneBranches([host, named]).referenced[1], 1);
    for (const b of [named, reader, duplicate, host]) b.close();
    const row = engine.prepareSceneBranch([
        {id: "row", kind: "group", lifetime: [1, 4], layer: huge, dependencies: []},
        {id: "face", parent: "row", layer: -huge, lifetime: [0, 10], extruded: true, dependencies: ["driver"]},
        {id: "hidden", parent: "row", lifetime: [4, 5]},
    ]);
    const driver = engine.prepareSceneBranch([{id: "driver", lifetime: [0, 9], extruded: true}]);
    const empty = engine.prepareSceneBranch([]);
    const plan = engine.joinSceneBranches([empty, row, driver]);
    assert.deepEqual([...plan.windows], [1, 4, 1, 4, 4, 4, 0, 9]);
    assert.deepEqual([...plan.referenced], [1, 1, 1, 0]);
    assert.deepEqual([...plan.order], [0, 3, 1, 2]);
    assert.deepEqual(plan.paints, [
        {index: 1, side: true}, {index: 3, side: true}, {index: 1, side: false}, {index: 3, side: false},
    ]);
    assert.deepEqual(engine.joinSceneBranches([driver, row]).paints.map(p => p.index), [0, 2, 0, 2]);
    const front = engine.prepareSceneBranch([{id: "front", layer: huge, lifetime: [1, 4]}]);
    assert.deepEqual(engine.joinSceneBranches([front, driver, row]).paints.map(p => p.index), [1, 3, 1, 3, 0]);
    const cyclic = engine.prepareSceneBranch([{id: "driver", lifetime: [1, 2], dependencies: ["face"]}]);
    assert.throws(() => engine.joinSceneBranches([cyclic, row]), /dependency cycle.*driver.*face/);
    assert.throws(() => engine.joinSceneBranches([row]), /missing visual dependency/);
    assert.throws(() => engine.joinSceneBranches([driver, driver]), /duplicate object/);
    assert.throws(() => engine.prepareSceneBranch([
        {id: "leaf", lifetime: [0, 1]}, {id: "child", parent: "leaf", lifetime: [0, 1]},
    ]), /invalid scene hierarchy/);
    assert.deepEqual(engine.joinSceneBranches([]).paints, []);
    for (const branch of [empty, row, driver, front, cyclic]) branch.close();
    driver.close();
    assert.throws(() => engine.joinSceneBranches([driver]), /closed/);
}
assert.deepEqual(engine.layoutRows([{id: "line", timing: [2, 3], display: [1, 4], bounds: [-1, -5, 130, 40]}],
    [0, 0, 1920, 1080]), [{id: "line", row: 0, position: [896, 900], display: [1, 4]}]);
const old = [1, 2, 1, 2, 0, 4, 0, 0, 0, 0];
const next = [3, 4, 3, 4, 1.5, 5, 0, 0, 0, 0];
assert.deepEqual([...engine.schedule(Float64Array.of(...old, ...next))], [0, 0, 2, -1, 1, 0, 2, 5, 0, -1]);
assert.throws(() => engine.schedule(Float64Array.of(...old, ...old)), /occupied/);
assert.deepEqual([...engine.timedPages(Float64Array.of(...old, 0, ...next, 0))], [0, 0, 0, 5, 0, 1, 0, 5]);
assert.deepEqual([...engine.laneDistances(Float64Array.of(0, 1, 2, 50, 1, 1, 2, 10), 20, 4)], [0, 54]);
assert.deepEqual([...engine.trackHandoffs(Float64Array.of(
    ...old, 0, 1, 0, 0, 10, 10, 0, 0, 4,
    ...next, 1, 2, 0, 0, 10, 10, 0, 1.5, 5,
))], [0, 0, 1, 2, 2]);

const group = engine.buildRecords(0, add => {
    assert.equal(add([1, 0]), 0);
    assert.equal(add([1, -0]), 2);
    assert.equal(add([1, 0], {tags: [1, 0]}), 4);
    assert.equal(add([1, 0], {material: true}), 6);
    assert.equal(add([1, 0]), 0);
    return add;
});
assert.throws(() => group.result([2]), /finished/);
assert.deepEqual([...group.sites.address], [4]);
assert.deepEqual([...group.sites.material], [6]);
const aligned = engine.buildRecords(2 ** 24 + 1, add => add([10]));
assert.equal(aligned.result, 2 ** 24 + 4);
assert.deepEqual([...aligned.values], [0, 0, 0, 10]);
const localRecords = Float32Array.of(1, -5, 1, 0, 2, 1);
assert.deepEqual([...engine.relocateRecords(localRecords, 10, [
    {type: "address", sites: [0]}, {type: "negativeAddress", sites: [1]},
    {type: "mask", sites: [2], mapping: [8, 20, 9, 21]}, {type: "case", sites: [4], mapping: [0, 6, 7]},
])], [11, -15, 9, 21, 7, 1]);
assert.throws(() => engine.relocateRecords(localRecords, 0, [{type: "mask", sites: [5], mapping: [1, 2]}]),
    /invalid/);
assert.deepEqual([...localRecords], [1, -5, 1, 0, 2, 1]);

const curve = {start: [0, 0], segments: [[0, 20, 20, 20, 20, 0]], closed: false};
const triangle = [{start:[0,0], segments:[[3,0],[0,4]], closed:true}];
assert.deepEqual(engine.pathBoolean(triangle,triangle,"difference"),[]);
assert.equal(engine.measurePolyline([engine.pathBoolean(triangle,triangle,"union")[0].start,
    ...engine.pathBoolean(triangle,triangle,"union")[0].segments]).signedArea,6);
const lineMeasure = engine.measurePolyline([[0,0],[3,0],[3,4],[3,4]]);
assert.deepEqual(lineMeasure.distances,[0,3,7,7]);
assert.deepEqual(lineMeasure.point(4/7),[3,1]);
assert.deepEqual(lineMeasure.slice(2/7,4/7),[[2,0],[3,0],[3,1]]);
assert.deepEqual(lineMeasure.prefix(1),[[0,0],[3,0],[3,4],[3,4]]);
assert.deepEqual(lineMeasure.resample(3),[[0,0],[3,.5],[3,4]]);
assert.equal(engine.measurePolyline([[0,0],[3,0],[0,4]]).signedArea,6);
assert.deepEqual(engine.measurePolyline([[0,0],[3,0]]).stroke(2),[{start:[0,1],segments:[[3,1],[3,-1],[0,-1]],closed:true}]);
assert.equal(engine.pathDrawing(triangle),"m 0.0000 0.0000 l 3.0000 0.0000 l 0.0000 4.0000 l 0.0000 0.0000");
assert.deepEqual(engine.morphPath(triangle,triangle,.27),triangle);
assert.deepEqual(engine.resamplePath(triangle,4)[0].segments.length,3);
assert.deepEqual(engine.intersectConvex(triangle,[[4,4],[4,8],[8,8],[8,4]]),[]);
assert.throws(()=>engine.morphPath(triangle,[{start:[0,0],segments:[[0,4],[3,0]]}],.5),/winding/);
assert.deepEqual([...engine.pathBounds([curve])], [0, 0, 20, 20]);
assert.deepEqual([...engine.flattenContour(curve, {tolerance: 10})], [0, 0, 10, 15, 20, 0]);
assert.throws(() => engine.flattenContour(curve, {tolerance: .1, maxPoints: 2}), /point budget/);
assert.deepEqual([...engine.contourGrid([curve], 2).bounds], [-2, -2, 24, 24]);
const pose = [3, 4, 1, 1, 0, 0, 0, 1];
assert.deepEqual([...engine.sampleAffine("compose", Float64Array.of(...pose, ...pose))], [6, 8, 1, 1, 0, 0, 0, 1]);
assert.deepEqual([...engine.sampleAffine("tilt_pop", Float64Array.of(...pose, 1, 0, 0, 1, 1, 0, 0, 0))], pose);
assert.equal(engine.sampleAffine("spin_flip", Float64Array.of(...pose, .5, 1, 1, 1, 0, 0, 0, 0))[7], .5);
const identity = [1, 0, 0, 1, 0, 0];
const scaled = [...engine.sampleGlyph("stretch", pose, .5, [3,4,1])];
assert.deepEqual(scaled.slice(1), [pose[1], 2.1, 1, 0, 0, 0, 1]);
assert.ok(Math.abs(scaled[0] - (pose[0] - 3.3)) < 1e-12);
assert.deepEqual([...engine.sampleGlyph("spin_flip", pose, .5, [1,1,1])],
    [...engine.sampleAffine("spin_flip", Float64Array.of(...pose,.5,1,1,1,0,0,0,0))]);
assert.throws(() => engine.sampleGlyph("utopia_out",pose,.4,[2,4,0]), /invalid glyph/);
const stretch = engine.glyphEnvelope("stretch", {pose, pivot: [0,0], parameters: [2, 0]});
assert.deepEqual(stretch.map(p => [...p]), [[1,0,0,1,3,4], [2,0,0,1,3,4]]);
assert.equal(engine.glyphEnvelope("tilt_pop", {pose, pivot: [2, 3], parameters: [5, 9]}).length, 5);
const maskPlane = [{bounds: [0, 0, 32, 32]}];
assert.deepEqual(engine.coverDrawPlanes(4, 2, maskPlane, {poses: [identity, [0, 1, -1, 0, 128, 0]]}),
    [{alternate: false, bounds: [0, 0, 2, 1]}]);
assert.deepEqual(engine.coverDrawPlanes(4, 2, maskPlane, {unbounded: true}),
    [{alternate: false, bounds: [0, 0, 4, 2]}]);
assert.deepEqual(engine.coverDrawPlanes(4, 2, maskPlane, {
    particle: {outer: identity, base: identity, inner: identity, peakScale: 1, offsetBounds: [64, 0, 96, 10]},
}), [{alternate: false, bounds: [0, 0, 3, 1]}]);
const layout = engine.batchDrawPlanes(3, 2, [
    {bounds: [1, 0, 3, 2]}, {bounds: [0, 0, 2, 1], alternate: true}, {bounds: [0, 0, 0, 1]},
]);
assert.deepEqual(layout.commands.map(c => [[...c.primary], [...c.alternate]]),
    [[[0], [1]], [[0], []], [[], [1]]]);
const lowered = engine.buildRecords(7, (add, drawSpan) => {
    const geo = add([2, 3]), ink = add([.5]), basis = add(identity);
    return drawSpan({layout, planes: [[geo, ink, -1], [geo, ink, -1], [geo, ink, -1]],
        state: [basis, -1, 1, -1, -1, -1, -1, 1, 1], local: true, alternate: true,
        first: 0, stop: 1, order: 2});
});
assert.equal(lowered.result.batched, true);
assert.equal(new DataView(lowered.result.bytes.buffer).getUint32(20, true), 5);
assert(lowered.sites.negativeAddress.length > 0);
const linked = engine.bindDrawSpans([{first: 0, stop: 1, order: 2, layout, addresses: [9, 15, 42]}]);
assert.deepEqual([...new Uint32Array(linked.buffer, 24)], [1, 9, 2, 2, 15, 1, 4, 15, 1, 5, 15, 1, 0, 42, 1]);
assert.throws(() => engine.batchDrawPlanes(1, 1, [{bounds: [0, 0, 2, 2]}]), /invalid/);

// A single tile, one record, one visible interval in a two-second scene.
const spans = new Uint8Array(88);
const view = new DataView(spans.buffer);
[64, 64, 64, 7, 10].forEach((x, i) => view.setUint32(i * 4, x, true));
view.setBigInt64(20, 10000n, true);
view.setFloat64(36, 2, true);
view.setUint32(48, 36, true);
view.setFloat64(60, 1, true);
view.setUint32(72, 1, true);
view.setUint32(80, 5, true);
view.setUint32(84, 1, true);
const index = engine.hookTileIndex(spans);
assert.equal(index.root, 14);
assert.deepEqual([...new Float32Array(index.records.buffer, index.records.byteOffset)], [1, 5, 2, 0, 7, 1, -1, 9]);
view.setUint32(16, 0, true);
assert.deepEqual(engine.hookTileIndex(spans).error, {time: 0, tile: 0, owner: 0, count: 1n, limit: 0n});
assert.throws(() => engine.hookTileIndex(spans.subarray(0, 80)), /truncated/);

assert.throws(() => engine.translateWgsl("invalid", "kara_effect_test"), /error/);
const offset = engine.translateWgsl("fn shift(t: f32) -> vec2<f32> { return vec2<f32>(t, t); }", "--offset-ir", "shift");
assert(offset.length > 0);
const mask = {width: 2, height: 1, pixels: Uint8Array.of(3, 4)};
const atlas = engine.packMasks([mask, {...mask, pixels: Uint8Array.of(1, 2)}, mask]);
assert.deepEqual(atlas.locations, [[0, 0], [2, 0], [0, 0]]);
assert.deepEqual([...atlas.pixels.slice(0, 4)], [3, 4, 1, 2]);
assert.deepEqual([...engine.glyphCells(Float64Array.of(0, 20, 3, 13, 1, 20, 0, 2, 1),
    {spaceWidthPercent: 20})], [0, 21, 0, 0, 20]);
assert.equal(engine.motionShader("FadeIn"), "alpha *= q;");
assert.equal(engine.motionShader("Tween", 1 | 64),
    "pos=mix(pos,pairAt(data+0),q);\nfill=roundEven(mix(fill*255.,rgbAt(data+2),q))/255.;");
assert.match(engine.motionShader("Transform", 3), /pow\(clamp/);
assert.match(engine.motionShader("tilt_pop"), /basisOf/);
assert.throws(() => engine.motionShader("missing"), /invalid/);
const shader = engine.assembleShader({sourceFps: 60});
assert(shader.includes("float(frame-1)/6.000000000000e+01"));
const hook = engine.encodeHook(Uint8Array.of(255), new Uint8Array(0), shader);
const source = new TextDecoder().decode(hook);
assert(source.startsWith("//!TEXTURE KARAMASK\n//!SIZE 2048 1\n//!FORMAT r8\n//!FILTER LINEAR\nff00"));
assert(source.endsWith(shader));
assert.throws(() => engine.encodeHook(new Uint8Array(), new Uint8Array(), shader, 10), /budget/);

assert.deepEqual([...engine.sampleTimes(.12, .76, 4, [.3, .3, .5, 1])], [.12, .25, .3, .5, .75, .76]);
assert.deepEqual([...engine.sampleTimes(.12, .12, 23.976)], [.12]);
assert.throws(() => engine.sampleTimes(1, 0, 30));
assert.throws(() => engine.sampleTimes(0, 5000, 60));

const clocks = [{breakpoints:[5.07,7]}, {breakpoints:[0,3]}, {parent:1,follow:{target:0,delay:-4},breakpoints:[1]}];
assert.deepEqual(engine.worldBreakpoints(clocks),[0,1,5.07-4,3]);
assert.deepEqual(engine.worldBreakpoints(clocks,[1,5.07-4]),[1,5.07-4]);
assert.deepEqual(engine.worldBreakpoints(clocks,[3,3]),[3]);
assert.throws(()=>engine.worldBreakpoints(clocks,[2,1]), /window/);
assert.throws(()=>engine.worldBreakpoints([{follow:{target:0},breakpoints:[]}]), /precede/);

const worldChannels = ["position", "scale", "skew", "rotation", "opacity"];
const worldLayers = [
    {base:{position:[4,2]},calls:[{effect:"Tween",parameters:[20,2],channels:["position"],start:0,duration:1}]},
    {base:{position:[8,0], opacity:.5}}, {base:{position:[39,14]}},
];
const worldNodes = [
    {layer:1, lifetime:[0,2]}, {layer:0, parent:0, lifetime:[.25,1]},
    {layer:2, lifetime:[0,2], follow:{target:1, delay:.125, offset:[2,6], channels:["position","opacity"], opacityFactor:.5}},
];
const worldLayer = {world:{fps:4,window:[0,2],nodes:worldNodes}};
const worldDescription = layer => ({width:64,height:32,start:0,end:2,sourceFps:4,motionLayers:[...worldLayers,layer],
    draws:[{first:0,stop:2,path:{rectangle:[4,4]},layerRefs:[3]}]});
const worldExpected = {calls:[{effect:"SamplePose",channels:worldChannels,start:0,duration:2,
    samples:[[0,18],[.5,20],[.75,24],[1,28],[1.125,30]].map(([t,x])=>[t,{position:[x,8],opacity:.25}])}]};
assert.deepEqual(engine.exportDraws(worldDescription(worldLayer)),engine.exportDraws(worldDescription(worldExpected)));
const invalidWorld = nodes => engine.exportDraws(worldDescription({world:{fps:4,window:[0,2],nodes}}));
assert.throws(()=>invalidWorld([{layer:0,parent:0,lifetime:[0,1]}]), /parent/);
assert.throws(()=>invalidWorld([{layer:0,follow:{target:1},lifetime:[0,1]}]), /follow target/);

// Delays of either sign can make an off-window source boundary visible.
// A captured, unsorted sample sequence must also fail outside this export.
const sampledSource = {calls:[{effect:"SamplePose",channels:["position"],start:4,duration:3,
    samples:[[4,{position:[1,2]}],[5.07,{position:[19,3]}]]}]};
const delayedSample = worldDescription({world:{fps:4,window:[0,2],nodes:[
    {layer:0,lifetime:[4,7]}, {layer:1,lifetime:[0,2],follow:{target:0,delay:-4}}
]}});
delayedSample.motionLayers[0] = sampledSource;
const expectedSample = worldDescription({calls:[{effect:"SamplePose",channels:worldChannels,start:0,duration:2,
    samples:[[0,{position:[1,2],opacity:.5}],[5.07-4,{position:[19,3],opacity:.5}]]}]});
assert.deepEqual(engine.exportDraws(delayedSample),engine.exportDraws(expectedSample));
const malformed = structuredClone(delayedSample);
malformed.motionLayers[0].calls[0].samples.reverse();
malformed.motionLayers[3].world.nodes[1].follow.delay=0;
assert.throws(()=>engine.exportDraws(malformed),/sample times must increase/);
const disconnected = structuredClone(delayedSample);
disconnected.motionLayers[3].world.nodes.unshift(
    ...Array.from({length:26},(_,i)=>({layer:2,lifetime:[0,2],
        ...(i ? {parent:i-1,follow:{target:i-1,delay:2**(-i)}} : {})})));
disconnected.motionLayers[3].world.nodes.at(-1).follow.target=26;
assert.deepEqual(engine.exportDraws(disconnected),engine.exportDraws(expectedSample));

const redBand = {priority: -5, appearance: "red", regions: [[10, 30], [5, 15]]};
const blueBand = {priority: 2, appearance: "blue", regions: [[20, 40], [55, 55]]};
const paintLayers = [redBand, blueBand];
const waitingPaint = {border:2, blur:1, shadowX:-3, rimWidth:4, opacity:.5,
    glow:{color:0x2288aa, border:4, blur:2, opacity:.8}};
const sungPaint = {border:1, glow:{color:0x669922, border:4, blur:2, opacity:.6}};
const timedUnit = {range:[0,1], axis:[10,40], notes:[[1,2,"a"],[2,2,"bc"]]};
function timedLayers(options, unit = timedUnit) {
    const [result] = engine.planTimingHighlights({length:1, units:[unit], ...options});
    return result.layers;
}
assert.deepEqual(timedLayers({readingUnits:true}), [{
    segment:null, color:null, reset:true, reverse:false, passes:[[1,2,10,20,0],[2,2,20,40,0]],
}]);
assert.deepEqual(timedLayers({reverse:true, wipe:false}, {...timedUnit, colors:[0,0]}), [{
    segment:null, color:0, reset:false, reverse:true, passes:[[1,1,25,40,0],[2,2,10,25,0]],
}]);
assert.deepEqual(timedLayers({reverse:true}, {...timedUnit, colors:[null,15]}), [
    {segment:0, color:null, reset:false, reverse:true, passes:[[1,2,25,40,0]]},
    {segment:1, color:15, reset:false, reverse:true, passes:[[2,2,10,25,0]]},
]);
assert.deepEqual(timedLayers({reverse:true, wipe:false}, {...timedUnit, repeat:true}), [{
    segment:null, color:null, reset:true, reverse:false, passes:[[1,1,10,40,0],[2,2,10,40,1]],
}]);
assert.deepEqual(timedLayers({}, {...timedUnit, axis:null}), []);
assert.throws(() => timedLayers({}, {...timedUnit, colors:[0]}), /one paint per segment/);
assert.throws(() => timedLayers({}, {...timedUnit, range:[1,2]}), /outside source/);

assert.deepEqual(engine.planHighlightPaint([waitingPaint, sungPaint], {tilt:-.5, scale:2, blendGlow:true}), {
    padding:12.75, glowLayer:-2, backed:true, blend:[.4,.6],
    layers:[{rimBorder:6,glowOpacity:.4},{rimBorder:null,glowOpacity:.6}],
});
assert.equal(engine.planHighlightPaint([{}, sungPaint], {blendGlow:true}).blend, null);
assert.equal(engine.planHighlightPaint([{}, sungPaint, sungPaint], {blendGlow:true}).glowLayer, -1);
assert.deepEqual(engine.planHighlightPaint([{}]), {padding:4, glowLayer:-1, backed:false,
    blend:null, layers:[{rimBorder:null,glowOpacity:null}]});
assert.throws(() => engine.planHighlightPaint([{rimWidth:-1}]), /width/);
const slots = (paint, regions, stride, face, rim = null, glow = null) => ({paint, regions, stride, face, rim, glow});
const projectedStack = (highlights) => ({projected:{body:[0,10], highlights}});
const paintStack = (layers, stack, options) => engine.planHighlightPaint(layers, {stack, ...options}).stack;
assert.deepEqual(paintStack([waitingPaint, sungPaint], "wipe", {blendGlow:true}),
    [slots(0,1,3,0,1,2), slots(1,1,1,3)]);
assert.deepEqual(paintStack([{}, {}, {}], projectedStack([[4,[[1,5,false]]],[-1,[[2,6,true]]]])),
    [slots(0,5,1,0), slots(2,4,1,5), slots(1,4,1,9)]);
assert.deepEqual(paintStack([{}, {rimWidth:1}, {}], projectedStack([[0,[[0,8,false]]],[0,[[5,10,true]]]])),
    [slots(0,5,1,0), slots(1,4,2,5,6), slots(2,4,1,13)]);
for (const passes of [[[0,3,false],[-1,5,false]], [[3,10,true],[8,11,true]]]) {
    assert.deepEqual(paintStack([{}, sungPaint], projectedStack([[0,passes]])),
        [slots(0,1,1,0), slots(1,1,2,1,null,2)]);
}
assert.deepEqual(paintStack([{}], projectedStack([])), [slots(0,2,1,0)]);
assert.throws(() => paintStack([{}], "wipe"), /waiting and sung/);
assert.throws(() => paintStack([{}], projectedStack([[0,[]]])), /match/);
assert.throws(() => paintStack([{}, {}], projectedStack([[0,[]]])), /pass bounds/);
// The compact plan can index draws beyond Wasm32 memory without expanding them.
{
    const count = 32768;
    const paints = Array(count + 1).fill({});
    const bands = Array(count).fill([0,[[1,2,false],[3,4,false]]]);
    const last = paintStack(paints, projectedStack(bands)).at(-1);
    assert.equal(last.face, 2 ** 32 + 1);
    assert.equal(last.regions, 4 * count);
}
assert.deepEqual(engine.highlightRegions(paintLayers, {mode:"layer"}), [
    [[5, 10], [0]], [[10, 15], [0]], [[15, 20], [0]], [[20, 30], [0, 1]], [[30, 40], [1]]
]);
const project = {body:[5, 50], drawing:[0, 90], glyphLeft:2, scale:2, owner:0};
assert.deepEqual(engine.highlightRegions(paintLayers, {mode:"priority", project}), [[-65536, 14]]);
assert.deepEqual(engine.highlightRegions(paintLayers, {mode:"priority", project:{...project,owner:null,complement:true}}), [[34,65536]]);
assert.throws(()=>engine.highlightRegions(paintLayers), /identical appearance/);
assert.throws(()=>engine.highlightRegions([redBand,{...blueBand,priority:-5}], {mode:"priority"}), /conflicting equal-priority/);
assert.throws(()=>engine.highlightRegions([redBand,{...blueBand,priority:-5}], {mode:"layer"}), /distinct priorities/);
