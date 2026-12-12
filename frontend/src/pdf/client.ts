import type { Operation, Reply, Result } from './protocol';

export class PdfError extends Error {
  block?: string;
  constructor(message: string, block?: string) {
    super(message);
    this.block = block;
  }
}

interface Pending {
  resolve: (value: Result) => void;
  reject: (error: Error) => void;
  timer: number;
}

export class PdfClient {
  private worker = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' });
  private jobs = new Map<number, Pending>();
  private serial = 0;
  private closed = false;

  constructor() {
    this.worker.onmessage = ({ data }: { data: Reply }) => {
      const job = this.jobs.get(data.id);
      if (!job) return;
      window.clearTimeout(job.timer);
      this.jobs.delete(data.id);
      if (data.result) job.resolve(data.result);
      else job.reject(new PdfError(data.error ?? '处理失败。', data.block));
    };
    this.worker.onerror = () => this.close('PDF 引擎启动失败，请刷新后重试。');
  }
  run<K extends Operation['kind']>(action: Operation & { kind: K }) {
    return new Promise<Result>((resolve, reject) => {
      if (this.closed) {
        reject(new Error('请重新选择 PDF。'));
        return;
      }
      const id = ++this.serial;
      const timer = window.setTimeout(() => this.close('处理超时，请将 PDF 拆分为较小的文件后重新选择。'), 120000);
      this.jobs.set(id, { resolve, reject, timer });
      this.worker.postMessage({ action, id }, 'file' in action ? [action.file] : []);
    }) as Promise<Extract<Result, { kind: K }>>;
  }
  close(reason = '已关闭文档。') {
    this.closed = true;
    this.worker.terminate();
    for (const job of this.jobs.values()) {
      window.clearTimeout(job.timer);
      job.reject(new PdfError(reason));
    }
    this.jobs.clear();
  }
}
