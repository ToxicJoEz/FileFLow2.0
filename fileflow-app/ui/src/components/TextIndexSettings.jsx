import React, {useState} from 'react';
import {useQueryClient} from '@tanstack/react-query';
import {useActor, useTextIndexInfo} from '../hooks/queries';
import {keys} from '../lib/queryClient';
import {getPy} from '../utils/pywebview';
import Modal from './common/Modal';
import {SkeletonText} from './common/Skeleton';
import {useRememberedShape} from '../utils/skeletonShape';

const MB = 1048576, GB = 1073741824;
export const INDEX_LIMITS = [256 * MB, 512 * MB, GB, 2 * GB, 5 * GB, 10 * GB];

export function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return '—';
  return bytes >= GB ? `${(bytes / GB).toFixed(bytes % GB ? 1 : 0)} GB` : `${(bytes / MB).toFixed(bytes < 10 * MB ? 1 : 0)} MB`;
}

export function describeIndex(info) {
  if (!info) return '';
  const files = `${info.files.toLocaleString()} file${info.files === 1 ? '' : 's'}`;
  return `${files} · ${formatBytes(info.bytes)} of ${formatBytes(info.limitBytes)} used`;
}

export default function TextIndexSettings() {
  // Cached in memory: shown at once when Settings opens again, then re-read from this PC.
  const query=useTextIndexInfo(),client=useQueryClient(),actor=useActor();
  const info=query.data||null,setInfo=result=>client.setQueryData(keys.textIndex(actor),result);
  const [actionError,setError]=useState(''),[busy,setBusy]=useState(false),[confirm,setConfirm]=useState(false);
  const error=actionError||(query.isError&&!info?(query.error?.bridgeMessage||'Search index information is unavailable.'):'');
  const shape=useRememberedShape('text_index_info',info,Boolean(info));
  async function call(method,...args){setBusy(true);setError('');try{const api=await getPy();const result=await api[method](...args);if(result.error)setError(result.error);else{setInfo(result);setConfirm(false);}}catch{setError('Unable to update the search index. Try again.');}finally{setBusy(false);}}
  const limits=info&&!INDEX_LIMITS.includes(info.limitBytes)?[...INDEX_LIMITS,info.limitBytes].sort((a,b)=>a-b):INDEX_LIMITS;
  return <div className="settings__row"><div className="settings__row-title">Search index</div><p className="settings__row-desc">Text read from your documents is kept on this PC so later searches (normal, fuzzy and semantic) skip re-reading them. When the index reaches its size limit, the least recently used files are removed first. Nothing in the index is uploaded.</p><div className="flex flex-wrap items-center gap-4 mt-3"><span className="text-sm text-[var(--text-secondary)]">{info?describeIndex(info):error?'Unavailable':<SkeletonText>{describeIndex(shape||{files:1200,bytes:48*MB,limitBytes:GB})}</SkeletonText>}</span><label className="text-sm text-[var(--text-secondary)] flex items-center gap-2">Size limit<select aria-label="Search index size limit" className="ui-input settings__select" disabled={busy||!info} value={(info||shape)?.limitBytes??GB} onChange={event=>call('set_text_index_limit',Number(event.target.value))}>{limits.map(limit=><option key={limit} value={limit}>{formatBytes(limit)}</option>)}</select></label><button className="ui-button ui-button--sm" disabled={busy} onClick={()=>setConfirm(true)}>Clear index</button></div>{error&&<p role="alert" className="text-sm text-red-300 mt-2">{error}</p>}<Modal isOpen={confirm} onClose={()=>{if(!busy)setConfirm(false);}} title="Clear search index?"><p className="text-sm text-[var(--text-secondary)]">The saved text of your documents will be removed from this PC. Your documents are not touched. The next search reads each file again, so it will be slower once.</p><div className="ui-modal__actions"><button className="ui-button ui-button--sm" disabled={busy} onClick={()=>setConfirm(false)}>Cancel</button><button className="ui-button ui-button--danger" disabled={busy} onClick={()=>call('clear_text_index')}>{busy?'Clearing…':'Clear index'}</button></div></Modal></div>;
}
