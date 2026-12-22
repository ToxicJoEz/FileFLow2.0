import api from './api';

export const getFeaturedPost = async () => {
  try {
    const res = await api.get('/blog');
    if (res.data.success && res.data.data.length > 0) {
      // Find the featured one, or fallback to the latest one
      const featured = res.data.data.find(post => post.isFeatured) || res.data.data[0];
      return featured;
    }
    return null;
  } catch (err) {
    console.error('Failed to fetch featured post', err);
    return null;
  }
};
