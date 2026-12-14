import { Capacitor } from '@capacitor/core';
import { Camera, CameraResultType, CameraSource, CameraDirection } from '@capacitor/camera';
import { FilePicker } from '@capawesome/capacitor-file-picker';
import type { PickedFile } from '@capawesome/capacitor-file-picker';

export type ImageSource = 'camera' | 'gallery';

export interface PickedImage {
    file: File;
    previewUrl: string;
    source: ImageSource;
}

export interface CaptureOptions {
    quality?: number;
    width?: number;
    height?: number;
    promptLabelHeader?: string;
    promptLabelPhoto?: string;
    promptLabelPicture?: string;
}

export interface GalleryOptions {
    multiple?: boolean;
    limit?: number;
}

const isNative = () => Capacitor.isNativePlatform();

function base64ToFile(base64: string, name: string, mimeType: string): File {
    const raw = base64.includes(',') ? base64.slice(base64.indexOf(',') + 1) : base64;
    const binary = atob(raw);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
        bytes[i] = binary.charCodeAt(i);
    }
    return new File([bytes], name, { type: mimeType || 'image/jpeg' });
}

function extensionFor(mimeType: string): string {
    if (mimeType === 'image/png') return 'png';
    if (mimeType === 'image/webp') return 'webp';
    if (mimeType === 'image/heic' || mimeType === 'image/heif') return 'heic';
    return 'jpg';
}

function webInput(opts: { multiple: boolean; capture: boolean; accept?: string }): Promise<File[]> {
    return new Promise((resolve) => {
        const input = document.createElement('input');
        input.type = 'file';
        input.accept = opts.accept ?? 'image/*';
        input.multiple = opts.multiple;
        if (opts.capture) {
            input.setAttribute('capture', 'environment');
        }
        input.style.display = 'none';
        document.body.appendChild(input);

        const cleanup = () => {
            input.remove();
        };

        input.addEventListener('change', () => {
            const files = input.files ? Array.from(input.files) : [];
            cleanup();
            resolve(files);
        });
        input.addEventListener('cancel', () => {
            cleanup();
            resolve([]);
        });

        input.click();
    });
}

function pickedFileToFile(picked: PickedFile): File {
    if (picked.blob) {
        return new File([picked.blob], picked.name, { type: picked.blob.type || picked.mimeType });
    }
    if (picked.data) {
        const mime = picked.mimeType || 'application/octet-stream';
        return base64ToFile(picked.data, picked.name, mime);
    }
    throw new Error(`Unable to read picked file: ${picked.name}`);
}

export const cameraService = {
    isNative,

    async capturePhoto(options: CaptureOptions = {}): Promise<File | null> {
        if (!isNative()) {
            const files = await webInput({ multiple: false, capture: true });
            return files[0] ?? null;
        }

        try {
            const photo = await Camera.getPhoto({
                quality: options.quality ?? 85,
                allowEditing: false,
                resultType: CameraResultType.DataUrl,
                source: CameraSource.Camera,
                direction: CameraDirection.Rear,
                width: options.width,
                height: options.height,
                promptLabelHeader: options.promptLabelHeader,
                promptLabelPhoto: options.promptLabelPhoto,
                promptLabelPicture: options.promptLabelPicture,
            });

            if (!photo.dataUrl) return null;
            const ext = extensionFor(photo.format ? `image/${photo.format}` : 'image/jpeg');
            return base64ToFile(photo.dataUrl, `camera-${Date.now()}.${ext}`, `image/${photo.format || 'jpeg'}`);
        } catch (error: any) {
            if (String(error?.message || '').toLowerCase().includes('cancel')) return null;
            if (String(error?.message || '').toLowerCase().includes('user cancelled')) return null;
            throw error;
        }
    },

    async pickFromGallery(options: GalleryOptions = {}): Promise<File[]> {
        const multiple = options.multiple ?? true;
        if (!isNative()) {
            return webInput({ multiple, capture: false });
        }

        const result = await FilePicker.pickImages({
            limit: multiple ? (options.limit && options.limit > 0 ? options.limit : 0) : 1,
            readData: true,
        });

        return result.files.map(pickedFileToFile);
    },

    async pickImagesOrVideos(options: GalleryOptions = {}): Promise<File[]> {
        const multiple = options.multiple ?? true;
        if (!isNative()) {
            return webInput({ multiple, capture: false, accept: 'image/*,video/*' });
        }

        const result = await FilePicker.pickMedia({
            limit: multiple ? (options.limit && options.limit > 0 ? options.limit : 0) : 1,
            readData: true,
        });

        return result.files.map(pickedFileToFile);
    },

    async requestPermissions(): Promise<{ camera: string; photos: string }> {
        if (!isNative()) return { camera: 'prompt', photos: 'prompt' };
        const permissions = await Camera.requestPermissions({ permissions: ['camera', 'photos'] });
        return { camera: permissions.camera, photos: permissions.photos };
    },

    createPreview(file: File): string {
        return URL.createObjectURL(file);
    },

    revokePreview(url: string): void {
        if (url.startsWith('blob:')) URL.revokeObjectURL(url);
    },
};

export default cameraService;
