import type { TargetLang } from '../lib/api';
import type { Changes, PageInfo } from './layout';

export type Edit = {changes:Changes; target:TargetLang};
export type Operation =
  | {kind:'open'; file:ArrayBuffer}
  | ({kind:'preview'; page:number} & Edit)
  | ({kind:'save'} & Edit);

export type Result =
  | {kind:'open';pages:PageInfo[]}
  | {kind:'preview';width:number;height:number;rgba:Uint8ClampedArray<ArrayBuffer>;scaled:string[]}
  | {kind:'save';file:Uint8Array<ArrayBuffer>;scaled:string[]};

export interface Reply {id:number;result?:Result;error?:string;block?:string}
