// Retain default shaders and textures in packed form so a card, detail page or
// reopened dialog can upload them to its own context without another compilation.
const cacheBudget = 32 * 1024 * 1024;
const compiled = new Map();
const compiling = new Map();
const pending = new Map();
let worker;
let serial = 0;
let cachedBytes = 0;

function startWorker() {
  const instance = new Worker(new URL("./compiler.worker.js", import.meta.url), {type: "module"});
  instance.onmessage = ({data}) => {
    const job = pending.get(data.id);
    if (!job) return;
    pending.delete(data.id);
    if (data.error) job.reject(new Error(data.error));
    else job.resolve(data);
  };
  function stop(error) {
    instance.terminate();
    worker = undefined;
    for (const job of pending.values()) job.reject(error);
    pending.clear();
  }
  instance.onerror = event => stop(new Error(event.message));
  instance.onmessageerror = () => stop(new Error("Could not read compiled preview data."));
  return instance;
}

function request(url, values) {
  return new Promise((resolve, reject) => {
    worker ??= startWorker();
    const id = ++serial;
    worker.postMessage({id, url, values});
    pending.set(id, {resolve, reject});
  });
}

export function compileScene(source, values) {
  const url = new URL(source, document.baseURI).href;
  if (values) return request(url, values);
  if (compiled.has(url)) {
    const result = compiled.get(url);
    compiled.delete(url);
    compiled.set(url, result);
    return Promise.resolve(result);
  }
  if (!compiling.has(url)) {
    const job = request(url).then(result => {
      const size = result.buffer.byteLength;
      if (size <= cacheBudget) {
        while (cachedBytes + size > cacheBudget) {
          const [oldUrl, oldResult] = compiled.entries().next().value;
          cachedBytes -= oldResult.buffer.byteLength;
          compiled.delete(oldUrl);
        }
        compiled.set(url, result);
        cachedBytes += size;
      }
      return result;
    }).finally(() => compiling.delete(url));
    compiling.set(url, job);
  }
  return compiling.get(url);
}
