import imageCompression from 'browser-image-compression';
import api from './api';

export interface ImageValidationOptions {
    maxSizeMB?: number;
    allowedTypes?: string[];
}

export interface CompressionOptions {
    maxSizeMB?: number;
    maxWidthOrHeight?: number;
    initialQuality?: number;
}

export interface UploadedImage {
    filename: string;
    url: string;
    phash?: string;
}

export interface UploadProgress {
    loaded: number;
    total: number;
    percent: number;
    fileIndex: number;
    fileCount: number;
}

const DEFAULT_MAX_SIZE_MB = 10;
const DEFAULT_ALLOWED = ['image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif'];

export function validateImage(file: File, options: ImageValidationOptions = {}): string | null {
    const maxSizeMB = options.maxSizeMB ?? DEFAULT_MAX_SIZE_MB;
    const allowed = options.allowedTypes ?? DEFAULT_ALLOWED;

    if (!file.type.startsWith('image/')) {
        return `${file.name} is not an image.`;
    }
    if (allowed.length > 0 && !allowed.includes(file.type)) {
        return `${file.name} is not a supported image type.`;
    }
    if (file.size > maxSizeMB * 1024 * 1024) {
        return `${file.name} is larger than ${maxSizeMB}MB.`;
    }
    return null;
}

export async function compressImage(file: File, options: CompressionOptions = {}): Promise<File> {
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

function fileFormData(files: File[]): FormData {
    const formData = new FormData();
    files.forEach((file) => formData.append('files', file));
    return formData;
}

export const imageService = {
    validateImage,
    compressImage,

    async uploadImages(
        files: File[],
        onProgress?: (progress: UploadProgress) => void,
        options: CompressionOptions = {},
    ): Promise<UploadedImage[]> {
        if (files.length === 0) return [];

        const prepared: File[] = [];
        for (const file of files) {
            prepared.push(await compressImage(file, options));
        }

        const formData = fileFormData(prepared);
        const response = await api.post('/listings/upload-multiple', formData, {
            timeout: 240000,
            onUploadProgress: (event) => {
                if (!onProgress || !event.total) return;
                onProgress({
                    loaded: event.loaded,
                    total: event.total,
                    percent: Math.round((event.loaded / event.total) * 100),
                    fileIndex: files.length,
                    fileCount: files.length,
                });
            },
        });
        return response.data;
    },

    async uploadImage(
        file: File,
        onProgress?: (progress: UploadProgress) => void,
        options: CompressionOptions = {},
    ): Promise<UploadedImage> {
        const prepared = await compressImage(file, options);
        const formData = new FormData();
        formData.append('file', prepared);
        const response = await api.post('/listings/upload', formData, {
            timeout: 120000,
            onUploadProgress: (event) => {
                if (!onProgress || !event.total) return;
                onProgress({
                    loaded: event.loaded,
                    total: event.total,
                    percent: Math.round((event.loaded / event.total) * 100),
                    fileIndex: 1,
                    fileCount: 1,
                });
            },
        });
        return response.data;
    },

    async uploadSequential(
        files: File[],
        onProgress?: (progress: UploadProgress) => void,
        options: CompressionOptions = {},
    ): Promise<UploadedImage[]> {
        const results: UploadedImage[] = [];
        const total = files.length;
        for (let index = 0; index < total; index += 1) {
            const uploaded = await this.uploadImage(files[index], (p) => {
                onProgress?.({
                    ...p,
                    fileIndex: index + 1,
                    fileCount: total,
                    percent: Math.round(((index + p.percent / 100) / total) * 100),
                });
            }, options);
            results.push(uploaded);
        }
        return results;
    },
};

export default imageService;
