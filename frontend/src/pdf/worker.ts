import { Engine, LayoutError } from './engine';
import type { Operation, Reply } from './protocol';

let engine: Engine | undefined;
let queue = Promise.resolve();
self.onmessage = ({ data }: { data: { id: number; action: Operation } }) => {
  // PDFium owns a single WASM heap. Never interleave two page edits.
  queue = queue.then(async () => {
    const reply: Reply = { id: data.id };
    try {
      engine ??= new Engine();
      const result = await engine.execute(data.action);
      reply.result = result;
      const transfer =
        result.kind === 'preview' ? [result.rgba.buffer] : result.kind === 'save' ? [result.file.buffer] : [];
      self.postMessage(reply, { transfer });
    } catch (error) {
      if (error instanceof LayoutError) reply.block = error.block;
      reply.error =
        error instanceof Error && /[\u4e00-\u9fff]/u.test(error.message)
          ? error.message
          : 'PDF 解析或写入失败，请检查文档结构和字体。';
      self.postMessage(reply);
    }
  });
};
