import CustomSelect from '../components/common/Select';
import React from 'react';
import { motion } from 'framer-motion';
import { ScanText, UploadCloud, FileImage, Settings2, Play, Sparkles } from 'lucide-react';

export default function OCR() {
  return (
    <motion.div 
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -10 }}
      transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
      className="functions-page w-full h-full min-h-full relative flex flex-col"
    >
      <p className="tool-preview-note" role="note"><Sparkles size={16} aria-hidden="true"/>OCR is a preview with sample data and doesn't work on your files yet.</p>
      <div className="flex flex-col lg:flex-row gap-6 relative z-10 mt-2 h-full pb-4">
        
        {/* Upload & Settings */}
        <div className="w-full lg:w-80 flex flex-col gap-6">
          <div className="function-card p-6 flex flex-col items-center justify-center text-center border-dashed border-2 border-[var(--border-default)] bg-[#0a0a12]/50 hover:bg-[var(--bg-input)] hover:border-[#bd8bd5] transition-all cursor-pointer h-48">
            <div className="w-12 h-12 rounded-full bg-[#bd8bd5]/10 flex items-center justify-center mb-3 text-[#bd8bd5]">
              <UploadCloud size={24} />
            </div>
            <h3 className="text-white font-normal mb-1">Upload File</h3>
            <p className="text-[12.5px] text-[var(--text-muted)]">Drag & drop an image or PDF</p>
          </div>
          
          <div className="function-card p-5 flex-1 flex flex-col">
            <h3 className="text-white font-normal mb-4 flex items-center gap-2">
              <Settings2 size={16} className="text-[#bd8bd5]" />
              Engine Settings
            </h3>
            <div className="space-y-4 text-sm flex-1">
              <div className="space-y-2">
                <label className="text-[var(--text-muted)]">Language</label>
                <CustomSelect className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-lg p-2.5 text-white outline-none focus:border-[#bd8bd5]">
                  <option>English (eng)</option>
                  <option>French (fra)</option>
                  <option>Spanish (spa)</option>
                </CustomSelect>
              </div>
              <div className="space-y-2">
                <label className="text-[var(--text-muted)]">PSM Mode (Page Segmentation)</label>
                <CustomSelect className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-lg p-2.5 text-white outline-none focus:border-[#bd8bd5]">
                  <option>3 - Fully automatic</option>
                  <option>6 - Uniform block of text</option>
                  <option>11 - Sparse text (Find as much as possible)</option>
                </CustomSelect>
              </div>
            </div>
            
            <button className="w-full mt-6 flex items-center justify-center gap-2 palette-primary-action py-3 rounded-lg font-normal transition-colors">
              <Play size={16} />
              Scan Document
            </button>
          </div>
        </div>

        {/* Preview Split View */}
        <div className="flex-1 flex flex-col md:flex-row gap-6">
          {/* Source Image */}
          <div className="flex-1 function-card flex flex-col overflow-hidden">
            <div className="p-4 border-b border-[var(--border-default)] flex items-center gap-2">
              <FileImage size={16} className="text-[var(--text-muted)]" />
              <h3 className="text-white font-normal text-sm">Source Image (invoice_scan.png)</h3>
            </div>
            <div className="flex-1 bg-[var(--bg-input)] p-4 flex items-center justify-center">
              <div className="text-[var(--text-muted)] text-sm text-center">
                <div className="w-48 h-64 border border-[var(--border-default)] bg-[var(--bg-input)] mx-auto rounded flex flex-col items-center justify-center relative overflow-hidden">
                   <div className="w-3/4 h-2 bg-[var(--border-default)] mb-4 rounded"></div>
                   <div className="w-1/2 h-2 bg-[var(--border-default)] mb-2 rounded"></div>
                   <div className="w-2/3 h-2 bg-[var(--border-default)] mb-8 rounded"></div>
                   <div className="w-full h-px bg-[var(--border-default)] mb-4"></div>
                   <div className="w-3/4 h-2 bg-[var(--border-default)] mb-2 rounded"></div>
                   <div className="absolute inset-0 bg-[#bd8bd5]/5 pointer-events-none"></div>
                </div>
              </div>
            </div>
          </div>
          
          {/* Extracted Text */}
          <div className="flex-1 function-card flex flex-col overflow-hidden">
            <div className="p-4 border-b border-[var(--border-default)] flex items-center justify-between">
              <h3 className="text-white font-normal text-sm">Extracted Text</h3>
              <span className="text-[12.5px] text-[#34d399]">98% Confidence</span>
            </div>
            <div className="flex-1 p-4 bg-[var(--bg-input)]">
              <textarea 
                className="w-full h-full bg-transparent text-[var(--text-primary)] text-sm outline-none resize-none font-mono"
                defaultValue={`INVOICE #49201\nDate: 2023-10-14\n\nBILL TO:\nAcme Corp\n123 Business Rd.\n\nSERVICES RENDERED:\n- Software Consultation (10 hrs) $1,500.00\n- Server Maintenance (5 hrs) $500.00\n\nTOTAL DUE: $2,000.00`}
                readOnly
              />
            </div>
          </div>
        </div>

      </div>
    </motion.div>
  );
}
