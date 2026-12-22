import api from './api.js';

export const login = async (credentials) => {
  const response = await api.post('/auth/login', credentials);
  return response.data;
};

export const register = async (details) => {
  const response = await api.post('/auth/register', details);
  return response.data;
};

export const googleLogin = async (accessToken) => {
  const response = await api.post('/auth/google', { accessToken });
  return response.data;
};

export const logout = async () => {
  try {
    const response = await api.post('/auth/logout');
    return response.data;
  } catch (err) {
    return { success: false };
  }
};
