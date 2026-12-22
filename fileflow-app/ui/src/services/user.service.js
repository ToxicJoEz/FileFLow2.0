import api from './api.js';

export const getMe = async (config) => {
  const response = await api.get('/users/me', config);
  return response.data;
};

export const updateMe = async (userData) => {
  const response = await api.put('/users/me', userData);
  return response.data;
};

export const updateEmail = async (data) => {
  const response = await api.put('/users/me/email', data);
  return response.data;
};

export const updatePassword = async (data) => {
  const response = await api.put('/users/me/password', data);
  return response.data;
};

export const uploadAvatar = async (avatarData) => {
  const response = await api.post('/users/me/avatar', { avatarData });
  return response.data;
};

export const deleteAvatar = async () => {
  const response = await api.delete('/users/me/avatar');
  return response.data;
};

export const deleteAccount = async () => {
  const response = await api.delete('/users/me');
  return response.data;
};

export const getMyStatistics = async (signal) => {
  const response = await api.get('/users/me/statistics', {signal});
  return response.data.data;
};
