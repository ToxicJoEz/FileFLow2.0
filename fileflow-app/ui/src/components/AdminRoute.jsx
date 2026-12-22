import React from 'react';
import { Navigate } from 'react-router-dom';
import { useAuthStore } from '../store/useAuthStore';

export default function AdminRoute({children}) {
  const user = useAuthStore(state => state.user);
  return user?.role === 'admin' ? children : <Navigate to="/" replace />;
}
