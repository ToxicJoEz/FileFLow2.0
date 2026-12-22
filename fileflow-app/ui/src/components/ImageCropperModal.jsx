import React, { useState, useCallback } from 'react';
import { createPortal } from 'react-dom';
import Cropper from 'react-easy-crop';
import { X, Crop } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

export default function ImageCropperModal({ imageSrc, onCropComplete, onCancel }) {
  const [crop, setCrop] = useState({ x: 0, y: 0 });
  const [zoom, setZoom] = useState(1);
  const [croppedAreaPixels, setCroppedAreaPixels] = useState(null);

  const handleCropComplete = useCallback((croppedArea, croppedAreaPixels) => {
    setCroppedAreaPixels(croppedAreaPixels);
  }, []);

  const handleSave = () => {
    onCropComplete(croppedAreaPixels);
  };

  return createPortal(
    <AnimatePresence>
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
        <motion.div 
          initial={{ opacity: 0 }} 
          animate={{ opacity: 1 }} 
          exit={{ opacity: 0 }} 
          className="image-cropper__overlay absolute inset-0"
          onClick={onCancel}
        />
        
        <motion.div 
          initial={{ opacity: 0, scale: 0.95, y: 20 }} 
          animate={{ opacity: 1, scale: 1, y: 0 }} 
          exit={{ opacity: 0, scale: 0.95, y: 20 }} 
          className="image-cropper__modal relative w-full max-w-md overflow-hidden flex flex-col"
        >
          
          <div className="image-cropper__header flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Crop size={18} className="text-purple-400" />
              <h3 className="image-cropper__header-title">Crop Avatar</h3>
            </div>
            <button type="button" className="image-cropper__header-close" onClick={onCancel}>
              <X size={20} />
            </button>
          </div>

          <div className="image-cropper__area relative w-full h-[320px]">
            <Cropper
              image={imageSrc}
              crop={crop}
              zoom={zoom}
              aspect={1}
              cropShape="round"
              showGrid={false}
              onCropChange={setCrop}
              onCropComplete={handleCropComplete}
              onZoomChange={setZoom}
            />
          </div>

          <div className="image-cropper__controls flex flex-col">
            <div className="flex items-center gap-4">
              <span className="image-cropper__zoom-label">Zoom</span>
              <input 
                type="range" 
                value={zoom}
                min={1}
                max={3}
                step={0.1}
                onChange={(e) => setZoom(e.target.value)}
                className="image-cropper__zoom-slider w-full"
              />
            </div>
            
            <div className="flex gap-3">
              <button className="ui-button flex-1" onClick={onCancel}>
                Cancel
              </button>
              <button className="ui-button ui-button--gold flex-1" onClick={handleSave}>
                Apply Crop
              </button>
            </div>
          </div>

        </motion.div>
      </div>
    </AnimatePresence>,
    document.body
  );
}
