import { useCallback, useState } from 'react';
import { cameraService, type CaptureOptions, type GalleryOptions } from '@/services/camera';
import { validateImage } from '@/services/imageService';

export interface UseImagePickerOptions {
    maxSizeMB?: number;
    acceptTypes?: string[];
}

export function useImagePicker(options: UseImagePickerOptions = {}) {
    const { maxSizeMB = 10 } = options;
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const validate = useCallback(
        (files: File[]): File[] => {
            const valid: File[] = [];
            for (const file of files) {
                const message = validateImage(file, maxSizeMB);
                if (message) {
                    setError(message);
                    continue;
                }
                valid.push(file);
            }
            return valid;
        },
        [maxSizeMB],
    );

    const capture = useCallback(
        async (captureOptions?: CaptureOptions): Promise<File[]> => {
            setLoading(true);
            setError(null);
            try {
                const file = await cameraService.capturePhoto(captureOptions);
                return file ? validate([file]) : [];
            } catch (err: any) {
                setError(err?.message || 'Unable to take photo.');
                return [];
            } finally {
                setLoading(false);
            }
        },
        [validate],
    );

    const pickFromGallery = useCallback(
        async (galleryOptions?: GalleryOptions): Promise<File[]> => {
            setLoading(true);
            setError(null);
            try {
                const files = await cameraService.pickFromGallery(galleryOptions);
                return validate(files);
            } catch (err: any) {
                setError(err?.message || 'Unable to open gallery.');
                return [];
            } finally {
                setLoading(false);
            }
        },
        [validate],
    );

    return { loading, error, capture, pickFromGallery, clearError: () => setError(null) };
}

export default useImagePicker;
