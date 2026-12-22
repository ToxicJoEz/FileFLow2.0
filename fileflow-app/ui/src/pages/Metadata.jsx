import React from 'react';
import { motion } from 'framer-motion';
import { Database, FolderOpen, Download, HardDrive, Sparkles } from 'lucide-react';

const mockMetadata = [
  { id: 1, name: 'DSC_0042.NEF', type: 'Image', author: 'Nikon D850', date: '2023-11-04 14:20', size: '45 MB' },
  { id: 2, name: 'Q3_Financials.pdf', type: 'PDF', author: 'John Doe', date: '2023-10-31 09:15', size: '2.4 MB' },
  { id: 3, name: 'Q3_Financials_v2.pdf', type: 'PDF', author: 'Jane Smith', date: '2023-11-01 11:30', size: '2.5 MB' },
  { id: 4, name: 'presentation.pptx', type: 'PowerPoint', author: 'Marketing Team', date: '2023-11-02 16:45', size: '12 MB' },
  { id: 5, name: 'IMG_4921.HEIC', type: 'Image', author: 'iPhone 14 Pro', date: '2023-11-05 08:12', size: '3.1 MB' },
];

export default function Metadata() {
  return (
    <motion.div 
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -10 }}
      transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
      className="functions-page w-full h-full min-h-full relative flex flex-col"
    >
      <p className="tool-preview-note" role="note"><Sparkles size={16} aria-hidden="true"/>Metadata is a preview with sample data and doesn't work on your files yet.</p>
      <div className="flex flex-col gap-6 relative z-10 mt-2 h-full pb-4">
        
        {/* Stats Row */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="function-card p-4 flex items-center gap-4">
            <div className="w-10 h-10 rounded-full bg-[#34d399]/10 flex items-center justify-center text-[#34d399]">
              <Database size={20} />
            </div>
            <div>
              <div className="text-[12.5px] text-[var(--text-muted)]">Files Scanned</div>
              <div className="text-xl font-semibold text-white">1,204</div>
            </div>
          </div>
          <div className="function-card p-4 flex items-center gap-4">
            <div className="w-10 h-10 rounded-full bg-[#34d399]/10 flex items-center justify-center text-[#34d399]">
              <HardDrive size={20} />
            </div>
            <div>
              <div className="text-[12.5px] text-[var(--text-muted)]">Total Size</div>
              <div className="text-xl font-semibold text-white">4.2 GB</div>
            </div>
          </div>
          <div className="function-card p-4 flex items-center justify-between">
            <div>
              <div className="text-[12.5px] text-[var(--text-muted)]">Extraction Status</div>
              <div className="text-white font-normal">Complete</div>
            </div>
            <div className="text-[#34d399] text-sm bg-[#34d399]/10 px-3 py-1 rounded-full">
              100%
            </div>
          </div>
        </div>

        {/* Data Table */}
        <div className="flex-1 function-card flex flex-col overflow-hidden">
          <div className="p-4 border-b border-[var(--border-default)] flex items-center justify-between">
            <h3 className="text-white font-normal">Extracted Data Preview</h3>
            
            <div className="flex items-center gap-3">
              <button className="flex items-center bg-[var(--border-default)] hover:bg-[#3d3a4d] text-white px-3 py-1.5 rounded-lg text-sm transition-colors border border-[#3d3a4d]">
                <FolderOpen size={14} className="mr-2" />
                Select Directory
              </button>
              <button className="flex items-center palette-primary-action font-normal px-3 py-1.5 rounded-lg text-sm transition-colors">
                <Download size={14} className="mr-2" />
                Export CSV
              </button>
            </div>
          </div>
          <div className="flex-1 overflow-auto p-0">
            <table className="w-full text-sm text-left">
              <thead className="text-[var(--text-muted)] bg-[var(--bg-input)] sticky top-0">
                <tr>
                  <th className="px-4 py-3 font-normal border-b border-[var(--border-default)]">File Name</th>
                  <th className="px-4 py-3 font-normal border-b border-[var(--border-default)]">Type</th>
                  <th className="px-4 py-3 font-normal border-b border-[var(--border-default)]">Author / Camera</th>
                  <th className="px-4 py-3 font-normal border-b border-[var(--border-default)]">Creation Date</th>
                  <th className="px-4 py-3 font-normal border-b border-[var(--border-default)]">Size</th>
                </tr>
              </thead>
              <tbody>
                {mockMetadata.map(file => (
                  <tr key={file.id} className="border-b border-[#2d2a3d]/50 hover:bg-[#ffffff05] transition-colors">
                    <td className="px-4 py-3 text-white truncate max-w-[200px]">{file.name}</td>
                    <td className="px-4 py-3 text-[var(--text-muted)]">{file.type}</td>
                    <td className="px-4 py-3 text-[var(--text-muted)]">{file.author}</td>
                    <td className="px-4 py-3 text-[var(--text-muted)]">{file.date}</td>
                    <td className="px-4 py-3 text-[var(--text-muted)]">{file.size}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

      </div>
    </motion.div>
  );
}
