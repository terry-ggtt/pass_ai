import {type Row} from './api';

/** Read non-content navigation for key from this tab's session storage; malformed/blocked storage falls back to an empty selection. */
export function readPosition(key:string):Row{try{const value=JSON.parse(sessionStorage.getItem('passai:position:'+key)||'{}');return value&&typeof value==='object'&&!Array.isArray(value)?value:{};}catch{return {};}}
/** Save only caller-selected IDs/view/index metadata for key; storage failure must not interrupt study or alter authorization. */
export function savePosition(key:string,value:Row):void{try{sessionStorage.setItem('passai:position:'+key,JSON.stringify(value));}catch{/* Browser storage is optional. */}}
