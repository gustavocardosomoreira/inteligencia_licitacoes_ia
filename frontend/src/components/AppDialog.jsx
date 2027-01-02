import React from 'react';
import Dialog from '@mui/material/Dialog';
import './AppDialog.css';

export function AppDialog({ open, onClose, busy = false, variant = 'confirmation', labelledBy, describedBy, role = 'dialog', children }) {
  return <Dialog open={open} onClose={busy ? undefined : onClose} aria-labelledby={labelledBy}
    aria-describedby={describedBy} role={role} maxWidth={false}
    slotProps={{ paper: { className: `app-dialog app-dialog--${variant}` }, backdrop: { className: 'app-dialog-backdrop' } }}>
    {children}
  </Dialog>;
}
