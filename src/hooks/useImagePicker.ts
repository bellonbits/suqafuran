import { useCallback, useRef, useState } from 'react';
import { cameraService } from '../services/cameraService';
import type { CaptureOptions, GalleryOptions, ImageSource } from '../services/cameraService';
import { imageService, validateImage } from '../services/imageService';
import type { CompressionOptions, UploadedImage, UploadProgress } from '../services/imageService';

export interface ImageItem {
    id: string;
    file: File;
    previewUrl: string;
    source: ImageSource;
    status: 'pending' | 'uploading' | 'done' | 'error';
    progress: number;
    url?: string;
    phash?: string;
    error?: string;
}

export interface UseImagePickerOptions {
    maxFiles?: number;
    maxSizeMB?: number;
    compression?: CompressionOptions;
}

export function useImagePicker(options: UseImagePickerOptions = {}) {
    const maxFiles = options.maxFiles ?? 10;
    const maxSizeMB = options.maxSizeMB ?? 10;
    const compression = options.compression;

    const [items, setItems] = useState<ImageItem[]>([]);
    const [error, setError] = useState<string | null>(null);
    const idRef = useRef(0);

    const addFiles = useCallback(
        (files: File[], source: ImageSource) => {
            setError(null);
            setItems((prev) => {
                const next = [...prev];
                for (const file of files) {
                    if (next.length >= maxFiles) {
                        setError(`You can add up to ${maxFiles} images.`);
                        break;
                    }
                    const invalid = validateImage(file, { maxSizeMB });
                    if (invalid) {
                        setError(invalid);
                        continue;
                    }
                    idRef.current += 1;
                    next.push({
                        id: `img-${idRef.current}`,
                        file,
                        previewUrl: cameraService.createPreview(file),
                        source,
                        status: 'pending',
                        progress: 0,
                    });
                }
                return next;
            });
        },
        [maxFiles, maxSizeMB],
    );

    const addFromCamera = useCallback(
        async (captureOptions?: CaptureOptions) => {
            try {
                const file = await cameraService.capturePhoto(captureOptions);
                if (file) addFiles([file], 'camera');
            } catch (err: any) {
                setError(err?.message || 'Camera capture failed.');
            }
        },
        [addFiles],
    );

    const addFromGallery = useCallback(
        async (galleryOptions?: GalleryOptions) => {
            try {
                const files = await cameraService.pickFromGallery(galleryOptions);
                if (files.length) addFiles(files, 'gallery');
            } catch (err: any) {
                setError(err?.message || 'Could not open the gallery.');
            }
        },
        [addFiles],
    );

    const removeItem = useCallback((id: string) => {
        setItems((prev) => {
            const target = prev.find((item) => item.id === id);
            if (target) cameraService.revokePreview(target.previewUrl);
            return prev.filter((item) => item.id !== id);
        });
    }, []);

    const clear = useCallback(() => {
        setItems((prev) => {
            prev.forEach((item) => cameraService.revokePreview(item.previewUrl));
            return [];
        });
        setError(null);
    }, []);

    const uploadAll = useCallback(async (): Promise<UploadedImage[]> => {
        const snapshot = items.filter((item) => item.status === 'pending' || item.status === 'error');
        const uploaded: UploadedImage[] = [];

        for (const item of snapshot) {
            setItems((prev) =>
                prev.map((i) => (i.id === item.id ? { ...i, status: 'uploading', progress: 0, error: undefined } : i)),
            );
            try {
                const result = await imageService.uploadImage(
                    item.file,
                    (progress: UploadProgress) => {
                        setItems((prev) =>
                            prev.map((i) => (i.id === item.id ? { ...i, progress: progress.percent } : i)),
                        );
                    },
                    compression,
                );
                uploaded.push(result);
                setItems((prev) =>
                    prev.map((i) =>
                        i.id === item.id
                            ? { ...i, status: 'done', progress: 100, url: result.url, phash: result.phash }
                            : i,
                    ),
                );
            } catch (err: any) {
                setItems((prev) =>
                    prev.map((i) =>
                        i.id === item.id
                            ? {
                                  ...i,
                                  status: 'error',
                                  error: err?.response?.data?.detail || err?.message || 'Upload failed.',
                              }
                            : i,
                    ),
                );
            }
        }

        return uploaded;
    }, [items, compression]);

    return {
        items,
        error,
        addFromCamera,
        addFromGallery,
        addFiles,
        removeItem,
        clear,
        uploadAll,
        maxFiles,
        remaining: Math.max(0, maxFiles - items.length),
    };
}

export default useImagePicker;
