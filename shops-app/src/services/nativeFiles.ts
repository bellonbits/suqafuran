import { Capacitor } from '@capacitor/core';
import { Filesystem, Directory } from '@capacitor/filesystem';
import { Share } from '@capacitor/share';
import { FilePicker } from '@capawesome/capacitor-file-picker';
import type { PickedFile, PickFilesOptions } from '@capawesome/capacitor-file-picker';

export interface FileValidationOptions {
    maxSizeMB?: number;
    allowedTypes?: string[];
}

export interface LocalFile {
    name: string;
    mimeType: string;
    size: number;
    path?: string;
    file: File;
}

export interface DownloadResult {
    uri: string;
    name: string;
}

const isNative = () => Capacitor.isNativePlatform();

const DEFAULT_ALLOWED = [
    'image/jpeg',
    'image/png',
    'image/webp',
    'image/heic',
    'image/heif',
    'application/pdf',
];

function base64ToFile(base64: string, name: string, mimeType: string): File {
    const raw = base64.includes(',') ? base64.slice(base64.indexOf(',') + 1) : base64;
    const binary = atob(raw);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return new File([bytes], name, { type: mimeType || 'application/octet-stream' });
}

function fileToBase64(file: File): Promise<string> {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ''));
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
    });
}

export function validateFile(
    meta: { name: string; size: number; mimeType: string },
    options: FileValidationOptions = {},
): string | null {
    const maxSizeMB = options.maxSizeMB ?? 25;
    const allowed = options.allowedTypes ?? DEFAULT_ALLOWED;
    if (options.allowedTypes && allowed.length > 0 && !allowed.includes(meta.mimeType)) {
        return `${meta.name} has an unsupported file type.`;
    }
    if (meta.size > maxSizeMB * 1024 * 1024) {
        return `${meta.name} is larger than ${maxSizeMB}MB.`;
    }
    return null;
}

async function pickedFileToFile(picked: PickedFile): Promise<File> {
    if (picked.blob) {
        return new File([picked.blob], picked.name, { type: picked.blob.type || picked.mimeType });
    }
    if (picked.data) {
        return base64ToFile(picked.data, picked.name, picked.mimeType);
    }
    if (picked.path) {
        const result = await Filesystem.readFile({ path: picked.path });
        if (typeof result.data === 'string') {
            return base64ToFile(result.data, picked.name, picked.mimeType);
        }
        return new File([result.data], picked.name, { type: picked.mimeType });
    }
    throw new Error(`Unable to read file: ${picked.name}`);
}

function webInput(opts: { multiple: boolean; accept: string }): Promise<File[]> {
    return new Promise((resolve) => {
        const input = document.createElement('input');
        input.type = 'file';
        input.accept = opts.accept;
        input.multiple = opts.multiple;
        input.style.display = 'none';
        document.body.appendChild(input);
        const cleanup = () => input.remove();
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

export const nativeFileService = {
    isNative,

    async pickFiles(options: PickFilesOptions = {}): Promise<File[]> {
        if (!isNative()) {
            const accept = (options.types ?? DEFAULT_ALLOWED).join(',');
            return webInput({ multiple: (options.limit ?? 0) !== 1, accept });
        }
        const result = await FilePicker.pickFiles(options);
        const files: File[] = [];
        for (const picked of result.files) {
            files.push(await pickedFileToFile(picked));
        }
        return files;
    },

    async pickDocuments(multiple = true, maxSizeMB = 25): Promise<LocalFile[]> {
        const files = await this.pickFiles({
            types: ['application/pdf', 'image/jpeg', 'image/png', 'image/webp'],
            limit: multiple ? 0 : 1,
            readData: true,
        });
        const output: LocalFile[] = [];
        for (const file of files) {
            const error = validateFile(file, { maxSizeMB });
            if (error) throw new Error(error);
            output.push({
                name: file.name,
                mimeType: file.type,
                size: file.size,
                file,
            });
        }
        return output;
    },

    async saveFile(file: File, directory: Directory = Directory.Data): Promise<string> {
        const dataUrl = await fileToBase64(file);
        const path = `downloads/${Date.now()}-${file.name}`;
        await Filesystem.writeFile({ path, data: dataUrl, directory, recursive: true });
        const { uri } = await Filesystem.getUri({ path, directory });
        return uri;
    },

    async saveBlobAndShare(blob: Blob, filename: string, title = filename): Promise<DownloadResult> {
        const file = new File([blob], filename, { type: blob.type || 'application/octet-stream' });
        if (!isNative()) {
            const objectUrl = URL.createObjectURL(blob);
            const anchor = document.createElement('a');
            anchor.href = objectUrl;
            anchor.download = filename;
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
            setTimeout(() => URL.revokeObjectURL(objectUrl), 10000);
            return { uri: objectUrl, name: filename };
        }
        const uri = await this.saveFile(file, Directory.Cache);
        await this.shareFile(uri, title);
        return { uri, name: filename };
    },

    async downloadFile(
        url: string,
        filename: string,
        onProgress?: (percent: number) => void,
        headers?: Record<string, string>,
    ): Promise<DownloadResult> {
        if (!isNative()) {
            const response = await fetch(url, headers ? { headers } : undefined);
            if (!response.ok) throw new Error('Download failed.');
            const blob = await response.blob();
            const objectUrl = URL.createObjectURL(blob);
            const anchor = document.createElement('a');
            anchor.href = objectUrl;
            anchor.download = filename;
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
            setTimeout(() => URL.revokeObjectURL(objectUrl), 10000);
            onProgress?.(100);
            return { uri: objectUrl, name: filename };
        }

        const path = `downloads/${Date.now()}-${filename}`;
        let listener: { remove: () => Promise<void> } | undefined;
        if (onProgress) {
            listener = await Filesystem.addListener('progress', (status) => {
                if (!status.contentLength) return;
                onProgress(Math.round((status.bytes / status.contentLength) * 100));
            });
        }
        try {
            await Filesystem.downloadFile({
                url,
                path,
                directory: Directory.Cache,
                recursive: true,
                ...(headers ? { headers } : {}),
            });
            const { uri } = await Filesystem.getUri({ path, directory: Directory.Cache });
            onProgress?.(100);
            return { uri, name: filename };
        } finally {
            if (listener) await listener.remove();
        }
    },

    async shareFile(uri: string, title = 'Share file'): Promise<void> {
        if (!isNative()) {
            if (navigator.share) {
                await navigator.share({ title, url: uri });
            } else {
                window.open(uri, '_blank');
            }
            return;
        }
        await Share.share({ title, url: uri, files: [uri], dialogTitle: title });
    },

    async shareLink(url: string, title = 'Suqafuran', text?: string): Promise<void> {
        if (!isNative()) {
            if (navigator.share) {
                await navigator.share({ title, text, url });
                return;
            }
            await navigator.clipboard.writeText(url);
            return;
        }
        await Share.share({ title, text, url, dialogTitle: title });
    },

    convertToFile: pickedFileToFile,
};

export default nativeFileService;
