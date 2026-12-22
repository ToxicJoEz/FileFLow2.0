import React, {useCallback,useState} from 'react';
import {useQueryClient} from '@tanstack/react-query';
import {useActor, useSemanticSettings} from '../hooks/queries';
import {keys} from '../lib/queryClient';
import {getPy} from '../utils/pywebview';
import {SkeletonText} from './common/Skeleton';
import PillTabs from './common/PillTabs';
import {useRememberedShape} from '../utils/skeletonShape';

const STATES = {
  off: 'Off',
  paused: 'Paused while you search',
  unavailable: 'Semantic search is not installed',
  ready: 'Up to date',
  waiting: 'Waiting until the PC is idle',
  preparing: 'Preparing files',
  error: 'Last run failed; it will retry',
};

export function describeBackground(background) {
  if (!background) return '';
  let text = STATES[background.state] || background.state;
  if (background.state === 'preparing' && background.filesTotal) text += ` · ${background.filesDone}/${background.filesTotal} files`;
  if (background.state === 'ready' && background.lastFinished) {
    text += ` · last checked ${new Date(background.lastFinished * 1000).toLocaleString()}`;
  }
  return text;
}

const DEVICES=[{id:'auto',label:'Automatic'},{id:'cpu',label:'Processor'},{id:'gpu',label:'Graphics card'}];

// One plain sentence about what the running worker actually uses.
export function describeDevice(device,worker){
  if(!worker||!worker.device)return 'The choice applies to your next semantic search.';
  const where=worker.device==='gpu'?'the graphics card':'the processor';
  const choice=worker.choice;
  if(device==='auto'&&choice){
    if(choice.reason==='no-gpu'||choice.reason==='no-onnx')return 'This PC has no supported graphics card, so it uses the processor.';
    if(choice.reason==='gpu-failed')return 'The graphics card could not run the model here, so it uses the processor.';
    if(choice.cpuMs&&choice.gpuMs){
      const ratio=worker.device==='gpu'?choice.cpuMs/choice.gpuMs:choice.gpuMs/choice.cpuMs;
      return `Now using ${where}, about ${ratio.toFixed(ratio<10?1:0)}× faster on this PC.`;
    }
    return `Now using ${where}.`;
  }
  return `Now using ${where}.${worker.fallback?` ${worker.fallback}`:''}`;
}

function Toggle({on, disabled, onClick, label}) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={onClick}
    className={`flex items-center settings__toggle ${on ? 'settings__toggle--active' : ''}`}><div className="settings__toggle-knob" /></button>;
}

export default function SemanticPerformanceSettings() {
  // Cached in memory and re-read every 5 seconds while shown (the worker's state can change).
  const query=useSemanticSettings(),client=useQueryClient(),actor=useActor();
  const info=query.data||null;
  const [actionError,setError]=useState(''),[busy,setBusy]=useState(false);
  const error=actionError||(query.isError&&!info?(query.error?.bridgeMessage||'Semantic settings are unavailable.'):'');
  const apply=useCallback(result=>{if(result?.error)setError(result.error);else if(result){setError('');client.setQueryData(keys.semanticSettings(actor),result);}},[client,actor]);
  const call=useCallback(async(name,...args)=>{setBusy(true);try{const api=await getPy();apply(await api[name](...args));}catch{setError('Unable to save this setting. Please try again.');}finally{setBusy(false);}},[apply]);
  // Until this PC answers, show the settings it had last time, as skeletons where the text can change.
  const shape=useRememberedShape('semantic_settings',info,Boolean(info));
  const shown=info||shape;
  const device=shown?.device||'auto';
  const worker=shown?.worker||{};
  return <>
    <div className="flex items-center justify-between settings__row gap-6">
      <div>
        <div className="settings__row-title">Run semantic search on</div>
        <p className="settings__row-desc">Automatic tries the processor and the graphics card once on this PC and uses whichever is faster. {info?describeDevice(device,worker):<SkeletonText>{describeDevice(device,worker)}</SkeletonText>}</p>
      </div>
      <PillTabs id="semantic-device" choice label="Run semantic search on" disabled={!info||busy} items={DEVICES.map(option=>({key: option.id, label: option.label}))} value={device} onChange={id=>call('set_semantic_device',id)}/>
    </div>
    <div className="settings__row">
      <div className="flex items-center justify-between">
        <div>
          <div className="settings__row-title">Prepare folders in the background</div>
          <p className="settings__row-desc">When the PC has been idle for two minutes, FileFlow prepares these folders so semantic searches in them start instantly. It stops as soon as you use the PC or start a search.</p>
        </div>
        <Toggle label="Prepare folders in the background" on={!!shown?.backgroundEnabled} disabled={!info||busy||!info.folders?.length} onClick={()=>call('set_semantic_background',!info.backgroundEnabled)}/>
      </div>
      <ul className="mt-3 space-y-2">
        {(shown?.folders||[]).map(folder=><li key={folder} className="flex items-center justify-between gap-3 text-sm text-[var(--text-secondary)]">
          {info?<span className="truncate" title={folder}>{folder}</span>:<SkeletonText className="truncate">{folder}</SkeletonText>}
          <button type="button" className="ui-button ui-button--sm" disabled={busy||!info} onClick={()=>call('remove_semantic_folder',folder)}>Remove</button>
        </li>)}
      </ul>
      <div className="flex items-center gap-4 mt-3">
        <button type="button" className="ui-button ui-button--sm" disabled={!info||busy} onClick={()=>call('add_semantic_folder')}>Add folder</button>
        {shown?.backgroundEnabled&&(info?<span className="text-sm text-[var(--text-secondary)]" aria-live="polite">{describeBackground(info.background)}</span>:
          <SkeletonText className="text-sm">{describeBackground(shape.background)}</SkeletonText>)}
      </div>
      {error&&<p role="alert" className="text-sm text-red-300 mt-2">{error}</p>}
    </div>
  </>;
}
