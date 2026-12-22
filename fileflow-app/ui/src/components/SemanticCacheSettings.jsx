import React, {useState} from 'react';
import {useQueryClient} from '@tanstack/react-query';
import {useActor, useSemanticCacheInfo} from '../hooks/queries';
import {keys} from '../lib/queryClient';
import {getPy} from '../utils/pywebview';
import Modal from './common/Modal';
import {SkeletonText} from './common/Skeleton';
import {useRememberedShape} from '../utils/skeletonShape';
export default function SemanticCacheSettings() {
  // Cached in memory: shown at once when Settings opens again, then re-read from this PC.
  const query=useSemanticCacheInfo(),client=useQueryClient(),actor=useActor();
  const info=query.data||null,setInfo=result=>client.setQueryData(keys.semanticCache(actor),result);
  const [actionError,setError]=useState(''),[busy,setBusy]=useState(false),[confirm,setConfirm]=useState(false);
  const error=actionError||(query.isError&&!info?(query.error?.bridgeMessage||'Cache information is unavailable.'):'');
  const shape=useRememberedShape('semantic_cache_info',info,Boolean(info));
  const size=bytes=>`${(bytes/1048576).toFixed(1)} MB on disk`;
  async function clear(){setBusy(true);setError('');try{const api=await getPy();const result=await api.clear_semantic_cache();if(result.error)setError(result.error);else{setInfo(result);setConfirm(false);}}catch{setError('Unable to clear the cache. Try again.');}finally{setBusy(false);}}
  return <div className="settings__row"><div className="settings__row-title">Semantic search cache</div><p className="settings__row-desc">Unused entries expire after 30 days. Prepared data is limited to 1 GB; least recently used entries are removed first. Original files and the downloaded model are kept.</p><div className="flex items-center gap-4 mt-3"><span className="text-sm text-[var(--text-secondary)]">{info?size(info.bytes):error?'Unavailable':<SkeletonText>{size(shape?.bytes??12900000)}</SkeletonText>}</span><button className="ui-button ui-button--sm" disabled={busy} onClick={()=>setConfirm(true)}>Clear cache</button></div>{error&&<p role="alert" className="text-sm text-red-300 mt-2">{error}</p>}<Modal isOpen={confirm} onClose={()=>{if(!busy)setConfirm(false);}} title="Clear semantic cache?"><p className="text-sm text-[var(--text-secondary)]">Prepared passages and embeddings for this account will be removed. Your documents and model remain. Future searches will prepare the files again.</p><div className="ui-modal__actions"><button className="ui-button ui-button--sm" disabled={busy} onClick={()=>setConfirm(false)}>Cancel</button><button className="ui-button ui-button--danger" disabled={busy} onClick={clear}>{busy?'Clearing…':'Clear cache'}</button></div></Modal></div>;
}
