import imageCompression from 'browser-image-compression';
import api from './api';

export interface CompressionOptions {
  maxSizeMB?: number;
  maxWidthOrHeight?: number;
  initialQuality?: number;
}

export interface UploadOptions {
  onProgress?: (percent: number) => void;
  compression?: CompressionOptions;
}

const DEFAULT_ALLOWED = ['image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif', 'image/gif'];

export function validateImage(file: File, maxSizeMB = 10, allowedTypes: string[] = DEFAULT_ALLOWED): string | null {
  if (!file.type.startsWith('image/')) {
    return `${file.name} is not an image.`;
  }
  if (allowedTypes.length > 0 && !allowedTypes.includes(file.type)) {
    return `${file.name} is not a supported image type.`;
  }
  if (file.size > maxSizeMB * 1024 * 1024) {
    return `${file.name} is larger than ${maxSizeMB}MB.`;
  }
  return null;
}

export async function compressImage(file: File, options: CompressionOptions = {}): Promise<File> {
  // Animated GIFs must be uploaded untouched; canvas re-encoding flattens them.
  if (file.type === 'image/gif') return file;
  try {
    const compressed = await imageCompression(file, {
      maxSizeMB: options.maxSizeMB ?? 1.5,
      maxWidthOrHeight: options.maxWidthOrHeight ?? 1920,
      initialQuality: options.initialQuality ?? 0.85,
      useWebWorker: true,
      fileType: 'image/jpeg',
    });
    return new File([compressed], file.name.replace(/\.[^.]+$/, '.jpg'), { type: 'image/jpeg' });
  } catch {
    return file;
  }
}

export const imageService = {
  validateImage,
  compressImage,

  async uploadImage(file: File, options: UploadOptions = {}): Promise<{ url: string; filename: string }> {
    const prepared = await compressImage(file, options.compression);
    const formData = new FormData();
    formData.append('file', prepared);

    const response = await api.post('/listings/upload', formData, {
      onUploadProgress: options.onProgress
        ? (event) => {
            if (!event.total) return;
            options.onProgress?.(Math.min(100, Math.round((event.loaded / event.total) * 100)));
          }
        : undefined,
    });

    options.onProgress?.(100);
    return response.data;
  },

  async uploadMultipleImages(files: File[], options: UploadOptions = {}): Promise<Array<{ url: string; filename: string }>> {
    if (!files || files.length === 0) {
      throw new Error('No files provided for upload');
    }

    const prepared = await Promise.all(files.map((file) => compressImage(file, options.compression)));

    const formData = new FormData();
    prepared.forEach((file) => {
      if (file && file.size > 0) {
        formData.append('files', file, file.name);
      }
    });

    const response = await api.post('/listings/upload-multiple', formData, {
      onUploadProgress: options.onProgress
        ? (event) => {
            if (!event.total) return;
            options.onProgress?.(Math.min(100, Math.round((event.loaded / event.total) * 100)));
          }
        : undefined,
    });

    options.onProgress?.(100);
    return response.data;
  },

  async uploadVideo(file: File, options: UploadOptions = {}): Promise<{ url: string; filename: string }> {
    const formData = new FormData();
    formData.append('file', file);

    const response = await api.post('/listings/upload-video', formData, {
      onUploadProgress: options.onProgress
        ? (event) => {
            if (!event.total) return;
            options.onProgress?.(Math.min(100, Math.round((event.loaded / event.total) * 100)));
          }
        : undefined,
    });

    options.onProgress?.(100);
    return response.data;
  },
};
