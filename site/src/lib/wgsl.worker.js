import init, {GlslFrontend, ShaderStage} from "web-naga";
import wasmUrl from "web-naga/web_naga_bg.wasm?url";
import {fragmentSource} from "./preview-wgsl";

const ready = init({module_or_path: wasmUrl});
self.onmessage = async ({data: {id, body, uniforms}}) => {
  let frontend, shader;
  try {
    await ready;
    frontend = GlslFrontend.new();
    shader = frontend.parse(fragmentSource(body, uniforms), ShaderStage.Fragment);
    self.postMessage({id, code: shader.to_wgsl()});
  } catch (error) {
    self.postMessage({id, error: String(error)});
  } finally {
    shader?.free();
    frontend?.free();
  }
};
