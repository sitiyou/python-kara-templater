// Only one expensive Python job runs at a time. Keep the latest pending
// revision per editor, and discard the interpreter on a change of owner.
const pending = new Map();
let active, worker, owner;

function dispatch() {
  if (active || !pending.size) return;
  const [editor, job] = pending.entries().next().value;
  pending.delete(editor);
  if (owner !== editor) {
    worker?.terminate();
    worker = null;
    owner = editor;
  }
  active = job;
  const finish = (data, fatal = false) => {
    if (active !== job) return;
    clearTimeout(timer);
    if (fatal) {
      worker?.terminate();
      worker = null;
    }
    active = null;
    if (data.error) job.reject(Error(data.error));
    else job.resolve(data);
    dispatch();
  };
  const timer = (job.timer = setTimeout(
    () => finish({error: "Python timed out. Run again to restart."}, true),
    30000,
  ));
  try {
    worker ??= new Worker(job.url, {type: "module"});
    worker.onmessage = (event) => finish(event.data);
    worker.onerror = (event) => finish({error: event.message || "Worker failed"}, true);
    worker.onmessageerror = () => finish({error: "Invalid worker response"}, true);
    worker.postMessage(job.data);
  } catch (error) {
    finish({error: String(error)}, true);
  }
}

export function compile(editor, url, data) {
  return new Promise((resolve, reject) => {
    pending.get(editor)?.resolve(null);
    pending.set(editor, {url, data, resolve, reject});
    dispatch();
  });
}

export function release(editor) {
  pending.get(editor)?.resolve(null);
  pending.delete(editor);
  if (owner === editor) {
    worker?.terminate();
    worker = owner = null;
    clearTimeout(active?.timer);
    active?.resolve(null);
    active = null;
    dispatch();
  }
}
