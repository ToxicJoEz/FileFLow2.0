import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { Ban, Trash2, Undo2, X, AlertTriangle, ShieldAlert } from 'lucide-react';

export default function AdminUserActionModal({ user, actionType, onConfirm, onCancel }) {
  const [reason, setReason] = useState('');
  const [deleteThreads, setDeleteThreads] = useState(false);
  const [deleteReplies, setDeleteReplies] = useState(false);
  const [isClosing, setIsClosing] = useState(false);

  useEffect(() => {
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = '';
    };
  }, []);

  const handleClose = () => {
    setIsClosing(true);
    setTimeout(onCancel, 250);
  };

  const handleConfirm = () => {
    setIsClosing(true);
    setTimeout(() => {
      onConfirm({ reason, deleteThreads, deleteReplies });
    }, 250);
  };

  if (!user || !actionType) return null;

  const isBanAction = actionType === 'ban';
  const isUnbanAction = actionType === 'unban';
  const isDeleteAction = actionType === 'delete';
  const isRestoreAction = actionType === 'restore';

  const getTitle = () => {
    if (isBanAction) return `Ban ${user.name}?`;
    if (isUnbanAction) return `Unban ${user.name}?`;
    if (isDeleteAction) return `Soft Delete ${user.name}'s Account?`;
    if (isRestoreAction) return `Restore ${user.name}'s Account?`;
    return 'Confirm Action';
  };

  const getDescription = () => {
    if (isBanAction) return `This will immediately block ${user.name} (@${user.handle || user.email}) from logging into FileFlow.`;
    if (isUnbanAction) return `This will remove the ban and allow ${user.name} to log in and use FileFlow again.`;
    if (isDeleteAction) return `This will mark ${user.name}'s account as deleted and block access without permanently deleting their data.`;
    if (isRestoreAction) return `This will restore ${user.name}'s account back to active status.`;
    return '';
  };

  const getIcon = () => {
    if (isBanAction) return <Ban size={24} color="var(--red)" />;
    if (isUnbanAction) return <ShieldAlert size={24} color="var(--green)" />;
    if (isDeleteAction) return <Trash2 size={24} color="var(--red)" />;
    if (isRestoreAction) return <Undo2 size={24} color="var(--gold)" />;
    return <AlertTriangle size={24} color="var(--gold)" />;
  };

  const getConfirmButtonText = () => {
    if (isBanAction) return 'Ban User';
    if (isUnbanAction) return 'Unban User';
    if (isDeleteAction) return 'Delete Account';
    if (isRestoreAction) return 'Restore Account';
    return 'Confirm';
  };

  const getConfirmButtonClass = () => {
    if (isBanAction || isDeleteAction) return 'btn-danger';
    return 'btn-primary';
  };

  return createPortal(
    <div 
      className={`modal-overlay ${isClosing ? 'anim-fade-out' : 'anim-fade-in'}`}
      onClick={handleClose}
    >
      <div 
        className={`modal-content modal-content--sm flex flex-col ${isClosing ? 'anim-slide-down' : 'anim-slide-up'}`}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Close button */}
        <button type="button" className="modal-close" onClick={handleClose} aria-label="Close">
          <X size={18} />
        </button>

        {/* Icon & Title */}
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', textAlign: 'center', marginBottom: '1rem' }}>
          <div 
            style={{
              width: '52px',
              height: '52px',
              borderRadius: '14px',
              background: isBanAction || isDeleteAction ? 'var(--red-dim)' : 'var(--purple-dim)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              marginBottom: '14px'
            }}
          >
            {getIcon()}
          </div>
          
          <h3 className="modal-title" style={{ marginBottom: 6 }}>
            {getTitle()}
          </h3>

          <p className="modal-sub">
            {getDescription()}
          </p>
        </div>

        {/* Ban Reason Input (Only for Ban action) */}
        {isBanAction && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', marginBottom: '1.25rem' }}>
            <label style={{ fontSize: '12.5px', color: 'var(--text-3)', fontFamily: 'var(--sans)', textTransform: 'uppercase' }}>
              Ban Reason (Shown to user)
            </label>
            <input 
              type="text" 
              className="input"
              placeholder="E.g. Violation of community guidelines, spam, etc."
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              style={{ fontSize: '13px', width: '100%' }}
              autoFocus
            />
          </div>
        )}

        {(isBanAction || isDeleteAction) && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', marginBottom: '1.25rem', background: 'var(--bg-2)', padding: '12px', borderRadius: '8px', border: '1px solid var(--border)' }}>
            <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer' }}>
              <span style={{ fontSize: '13px', color: 'var(--text)' }}>Delete all user's threads (Soft)</span>
              <input type="checkbox" checked={deleteThreads} onChange={e => setDeleteThreads(e.target.checked)} style={{ cursor: 'pointer' }} />
            </label>
            <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer' }}>
              <span style={{ fontSize: '13px', color: 'var(--text)' }}>Delete all user's replies (Soft)</span>
              <input type="checkbox" checked={deleteReplies} onChange={e => setDeleteReplies(e.target.checked)} style={{ cursor: 'pointer' }} />
            </label>
          </div>
        )}

        {/* Actions */}
        <div style={{ display: 'flex', gap: '10px', marginTop: '0.5rem' }}>
          <button 
            type="button" 
            className="btn-outline btn-sm" style={{ flex: 1 }} 
            onClick={handleClose}
          >
            Cancel
          </button>
          <button 
            type="button" 
            className={getConfirmButtonClass()} 
            style={{ flex: 1, padding: '9px 16px', fontSize: '13px', justifyContent: 'center' }} 
            onClick={handleConfirm}
          >
            {getConfirmButtonText()}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
