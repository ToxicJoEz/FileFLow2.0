// Middle column: where the DXF files go, how they look, and the button that starts the run.
// The common choices are always in view; the rarer switches sit under "More options".
// Choices are remembered between visits (see usePdfCadStore).
import React, { useId } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { CheckCircle2, ChevronDown, DraftingCompass, FolderOutput, Info, Loader2, Plus, ShieldCheck, SlidersHorizontal } from 'lucide-react';
import PillTabs from '../common/PillTabs';
import { useShallow } from 'zustand/react/shallow';
import { DEFAULT_SETTINGS, usePdfCadStore } from '../../store/usePdfCadStore';
import { dxfNames, formatShort, plural, scaleFactorValid } from './cadUtils';

const OUTPUT = [
  { key: 'beside', label: 'Next to each file' },
  { key: 'folder', label: 'In one folder' },
];
const COLOURS = [
  { key: 'smart', label: 'Suit the screen', help: 'Black or white to suit the CAD screen: black lines take the CAD’s own black-or-white colour, so they show on a dark or a light background. Other colours stay as they are.' },
  { key: 'black', label: 'Black', help: 'Every line and letter is black.' },
  { key: 'white', label: 'White', help: 'Every line and letter is white.' },
  { key: 'pdf', label: 'As in the PDF', help: 'Same colours as the PDF: each line keeps the colour it is printed in.' },
];
const SCALES = [
  { key: 'paper', label: 'Paper size', help: 'Paper size, 1:1 in millimetres: 1 mm on the sheet is 1 unit in the DXF.' },
  { key: 'drawing', label: 'Real size', help: 'Real size, from the scale printed on the sheet (1:N). A page with no scale on it stays at paper size, and the results say which pages.' },
  { key: 'factor', label: 'Multiply', help: 'Every size is multiplied by this number. For example 100 turns a 1:100 sheet into real-world millimetres.' },
];
const MORE = [
  { key: 'notesAsParagraphs', label: 'Notes as paragraphs', help: 'Each numbered note becomes one block of text instead of one line per row.' },
  { key: 'dimensionObjects', label: 'Dimensions as dimension objects', help: 'Arrows, extension lines and the value become one CAD dimension, keeping the written value.' },
  { key: 'symbolBlocks', label: 'Instrument symbols as blocks', help: 'Repeated instrument bubbles become one block, with the tag as attributes.' },
  { key: 'smallFiles', label: 'Smaller DXF files', help: 'Touching lines are joined and coordinates kept to the precision that matters. The drawing looks the same.' },
  { key: 'readPen', label: 'Read red and blue pen mark-ups on colour scans', help: 'They become review comments instead of drawing lines. Leave this off for drawings plotted in colour.' },
];

function Option({ name, label, help, checked, onChange }) {
  const id = useId();
  return (
    <div className="pc-opt">
      <input id={id} type="checkbox" checked={checked} onChange={(e) => onChange(name, e.target.checked)} aria-describedby={`${id}-help`} />
      <label htmlFor={id}>
        <strong>{label}</strong>
        <span id={`${id}-help`}>{help}</span>
      </label>
    </div>
  );
}

function Group({ title, children, id }) {
  return (
    <div className="pc-group" role="group" aria-labelledby={id}>
      <h3 id={id} className="pc-group__title">{title}</h3>
      {children}
    </div>
  );
}

// Where the files go and what they are called, said plainly before anything is written.
function WhereNote({ output, sample }) {
  const [one] = dxfNames(sample, 1);
  const many = dxfNames(sample, 2);
  return (
    <div className="pc-where">
      <p>
        {output.mode === 'folder'
          ? <>All DXF files go to <strong>{output.folder || 'the folder you choose'}</strong>{output.keepFolders ? ', in the same subfolders as the added folders' : ''}.</>
          : <>Each DXF goes in the same folder as the file it comes from.</>}
        {' '}A one-page file becomes <code>{one}</code>; a file with more pages
        becomes <code>{many[0]}</code>, <code>{many[1]}</code>…
      </p>
      <p className="pc-where__safe"><ShieldCheck size={14} /> Nothing is ever replaced: if a name is taken, the new file gets “(2)”. Your originals are only read, never changed.</p>
    </div>
  );
}

function Summary({ totals, inspecting }) {
  const time = totals.seconds > 0 ? formatShort(totals.seconds) : '';
  return (
    <dl className="pc-sum" aria-label="This batch">
      <div><dt>Files</dt><dd>{totals.files.toLocaleString()}</dd></div>
      <div><dt>Pages</dt><dd>{totals.pages ? totals.pages.toLocaleString() : '–'}{inspecting && totals.pages ? '+' : ''}</dd></div>
      <div><dt>Scanned</dt><dd>{totals.pages ? totals.scanned.toLocaleString() : '–'}</dd></div>
      <div className="pc-sum__time"><dt>Takes about</dt><dd>{inspecting && !time ? <span className="pc-sum__busy">Working out…</span> : time || '–'}</dd></div>
    </dl>
  );
}

export default function CadSettingsPanel({ locked, finished, totals, inspecting, blocked, sample, onChooseFolder, onStart, starting, onStartOver }) {
  const s = usePdfCadStore(useShallow((state) => Object.fromEntries(Object.keys(DEFAULT_SETTINGS).map((k) => [k, state[k]]))));
  const { setOption, setOutput } = usePdfCadStore.getState();
  const ids = { where: useId(), colours: useId(), size: useId(), text: useId() };
  const colour = COLOURS.find((c) => c.key === s.colours) || COLOURS[0];
  const scale = SCALES.find((c) => c.key === s.scale) || SCALES[0];
  const moreOn = MORE.filter((m) => s[m.key]).length;
  const factorBad = s.scale === 'factor' && !scaleFactorValid(s.scaleFactor);
  const factorId = useId();
  const editable = !locked;

  return (
    <section className="be-panel pc-settings" aria-labelledby="pc-settings-title">
      <header className="be-panel__head">
        <span className="be-panel__icon"><SlidersHorizontal size={17} /></span>
        <div className="be-panel__title">
          <h2 id="pc-settings-title">Settings</h2>
          <p>{locked ? 'Locked while converting' : finished ? 'For the next batch, remembered' : 'Remembered for next time'}</p>
        </div>
      </header>

      <div className="pc-settings__scroll">
        <fieldset className="pc-fieldset" disabled={!editable}>
          <legend className="sr-only">Conversion settings</legend>

          <Group title="Where the DXF files go" id={ids.where}>
            <PillTabs id="pc-output" choice label="Where the DXF files go" items={OUTPUT} value={s.output.mode} onChange={(mode) => setOutput({ mode })} disabled={!editable} className="pc-pills" />
            <AnimatePresence initial={false}>
              {s.output.mode === 'folder' && (
                <motion.div className="pc-collapse" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}>
                  <div className="pc-folder">
                    <span className={`be-run__path${s.output.folder ? '' : ' is-empty'}`} title={s.output.folder}><FolderOutput size={16} /> {s.output.folder || 'No folder chosen yet'}</span>
                    <button type="button" className="ui-button ui-button--sm" onClick={onChooseFolder}>Choose…</button>
                  </div>
                  <label className="be-check pc-keep">
                    <input type="checkbox" checked={s.output.keepFolders} onChange={(e) => setOutput({ keepFolders: e.target.checked })} />
                    <span>Keep the subfolders of added folders</span>
                  </label>
                </motion.div>
              )}
            </AnimatePresence>
            <WhereNote output={s.output} sample={sample} />
          </Group>

          <Group title="Colours" id={ids.colours}>
            <PillTabs id="pc-colours" choice label="Colours" items={COLOURS} value={s.colours} onChange={(v) => setOption('colours', v)} disabled={!editable} className="pc-pills" />
            <p className="pc-help">{colour.help}</p>
          </Group>

          <Group title="Size" id={ids.size}>
            <PillTabs id="pc-scale" choice label="Size" items={SCALES} value={s.scale} onChange={(v) => setOption('scale', v)} disabled={!editable} className="pc-pills" />
            <p className="pc-help">{scale.help}</p>
            {s.scale === 'factor' && (
              <div className="pc-factor">
                <label htmlFor={factorId}>Multiply by</label>
                <input id={factorId} className={`be-input pc-factor__input${factorBad ? ' is-bad' : ''}`} type="number" min="0" step="any" inputMode="decimal"
                  value={s.scaleFactor} onChange={(e) => setOption('scaleFactor', e.target.value)} aria-invalid={factorBad} aria-describedby={factorBad ? `${factorId}-bad` : undefined} />
                {factorBad && <span id={`${factorId}-bad`} className="pc-factor__bad">Enter a number above 0.</span>}
              </div>
            )}
          </Group>

          <Group title="Text and scans" id={ids.text}>
            <Option name="readScans" checked={s.readScans} onChange={setOption} label="Read scanned pages"
              help="Traces the lines and reads the text on pages that are pictures. Off: the scan is placed in the DXF as a picture only." />
            <Option name="plottedLettering" checked={s.plottedLettering} onChange={setOption} label="Plotted lettering as text"
              help="Letters the PDF draws as pen strokes are read back as editable text. The strokes are kept on a hidden layer." />
          </Group>

          <div className="pc-more">
            <button type="button" className="pc-more__toggle" aria-expanded={s.moreOpen} aria-controls="pc-more-body" onClick={() => setOption('moreOpen', !s.moreOpen)}>
              <ChevronDown size={15} className={s.moreOpen ? 'is-open' : ''} />
              More options
              {moreOn > 0 && <span className="pc-more__count">{moreOn} on</span>}
            </button>
            <AnimatePresence initial={false}>
              {s.moreOpen && (
                <motion.div id="pc-more-body" className="pc-collapse" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}>
                  <div className="pc-more__body">
                    {MORE.map((m) => <Option key={m.key} name={m.key} checked={s[m.key]} onChange={setOption} label={m.label} help={m.help} />)}
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </fieldset>
      </div>

      <footer className="pc-go">
        {!finished && <Summary totals={totals} inspecting={inspecting} />}
        {totals.unreadable > 0 && !locked && !finished && (
          <p className="pc-go__note"><Info size={14} /> {plural(totals.unreadable, 'file')} can't be read and will be left out.</p>
        )}
        {finished ? (
          <button type="button" className="ui-button ui-button--gold pc-go__btn" onClick={onStartOver}><Plus size={16} /> Convert more</button>
        ) : locked ? (
          <button type="button" className="ui-button ui-button--gold pc-go__btn" disabled><Loader2 size={16} className="animate-spin" /> Converting…</button>
        ) : (
          <>
            <button type="button" className="ui-button ui-button--gold pc-go__btn" onClick={onStart} disabled={Boolean(blocked) || starting} aria-describedby={blocked ? 'pc-go-why' : undefined}>
              {starting ? <Loader2 size={16} className="animate-spin" /> : <DraftingCompass size={16} />}
              {totals.files ? `Convert ${plural(totals.files, 'file')}` : 'Convert'}
            </button>
            {blocked
              ? <p id="pc-go-why" className="pc-go__why">{blocked}</p>
              : <p className="pc-go__why pc-go__why--ok"><CheckCircle2 size={14} /> Ready. Each page becomes one DXF file.</p>}
          </>
        )}
      </footer>
    </section>
  );
}
