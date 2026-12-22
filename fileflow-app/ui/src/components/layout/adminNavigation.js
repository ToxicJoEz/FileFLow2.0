import { Activity } from 'lucide-react';

export const getAdminNavItems = user => user?.role === 'admin'
  ? [{icon: Activity, label: 'Admin Logs', path: '/admin/logs'}] : [];
