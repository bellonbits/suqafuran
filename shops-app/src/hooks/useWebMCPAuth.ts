import { useEffect } from 'react';

interface WebMCPToolDef {
  name: string;
  description: string;
  inputSchema?: Record<string, unknown>;
  execute: (input: Record<string, unknown>) => Promise<unknown> | unknown;
}

interface NavigatorWithModelContext extends Navigator {
  modelContext?: {
    registerTool?: (tool: WebMCPToolDef) => void;
    unregisterTool?: (name: string) => void;
  };
}

/**
 * Registers non-sensitive WebMCP context tools on auth screens when the browser
 * supports `navigator.modelContext` (Chrome WebMCP). Never exposes passwords or OTPs.
 */
export function useWebMCPAuth(options: {
  page: 'login' | 'signup' | 'reset-password';
  method?: 'email' | 'phone';
  step?: string;
  onSwitchMethod?: (method: 'email' | 'phone') => void;
}) {
  useEffect(() => {
    if (typeof navigator === 'undefined') return;
    const mc = (navigator as NavigatorWithModelContext).modelContext;
    if (!mc?.registerTool) return;

    const statusToolName = `suqafuran_auth_${options.page.replace('-', '_')}_state`;
    try {
      mc.registerTool({
        name: statusToolName,
        description: `Inspect current Suqafuran ${options.page} form state (method and step, no secrets).`,
        inputSchema: { type: 'object', properties: {} },
        execute: () => ({
          page: options.page,
          method: options.method ?? 'email',
          step: options.step ?? 'form',
        }),
      });

      if (options.onSwitchMethod) {
        mc.registerTool({
          name: 'suqafuran_auth_switch_method',
          description: 'Switch Suqafuran authentication method between email and phone.',
          inputSchema: {
            type: 'object',
            properties: {
              method: { type: 'string', enum: ['email', 'phone'] },
            },
            required: ['method'],
          },
          execute: (input) => {
            const next = input?.method === 'phone' ? 'phone' : 'email';
            options.onSwitchMethod?.(next);
            return { ok: true, method: next };
          },
        });
      }
    } catch {
      // Ignore if browser rejects duplicate or restricted WebMCP registrations
    }

    return () => {
      try {
        mc.unregisterTool?.(statusToolName);
        if (options.onSwitchMethod) {
          mc.unregisterTool?.('suqafuran_auth_switch_method');
        }
      } catch {
        // Ignore cleanup errors
      }
    };
  }, [options.page, options.method, options.step, options.onSwitchMethod]);
}
