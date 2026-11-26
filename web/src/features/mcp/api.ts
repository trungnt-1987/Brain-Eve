// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/mcp and /api/plugins (EVE-025..027). Secret values are write-only.

import { request } from '../../api';
import type { ToolLevel } from '../../chat/socket';

export interface ToolInfo {
  name: string;
  description: string;
  source: string;
  default_level: ToolLevel;
  level: ToolLevel;
  enabled: boolean;
}

export interface PluginTool {
  name: string;
  description: string;
  level: ToolLevel;
}

export interface PluginInfo {
  id: string;
  status: 'off' | 'on' | 'changed' | 'invalid';
  enabled: boolean;
  name: string | null;
  version: string | null;
  description: string | null;
  author: string | null;
  license: string | null;
  sha256: string | null;
  error: string | null;
  tools: PluginTool[];
}

export interface ServerConfig {
  command?: string | null;
  args?: string[];
  env?: Record<string, string>;
  cwd?: string | null;
  url?: string | null;
  headers?: Record<string, string>;
  oauth?: boolean;
  scope?: string | null;
}

export interface ServerInput {
  id: string;
  name: string;
  transport: 'stdio' | 'http';
  enabled: boolean;
  default_level: ToolLevel;
  trust_annotations: boolean;
  config: ServerConfig;
}

export interface ServerInfo {
  id: string;
  name: string;
  transport: 'stdio' | 'http';
  enabled: boolean;
  default_level: ToolLevel;
  trust_annotations: boolean;
  command: string | null;
  args: string[];
  env_keys: string[];
  url: string | null;
  header_keys: string[];
  oauth: boolean;
  oauth_connected: boolean;
  tools: string[];
  connected: boolean;
  last_error: string | null;
}

export const listTools = () => request<ToolInfo[]>('GET', '/api/mcp/tools');

/** ``level: null`` goes back to the tool's default. ``code`` (TOTP) is needed to leave a tool on at
 * full when it was not before (round 6, B2). */
export interface ToolPatch {
  level?: ToolLevel | null;
  enabled?: boolean;
  code?: string;
}

export const patchTool = (name: string, patch: ToolPatch) =>
  request<ToolInfo[]>('PATCH', `/api/mcp/tools/${encodeURIComponent(name)}`, patch);

export const listPlugins = () => request<PluginInfo[]>('GET', '/api/plugins');
export const rescanPlugins = () => request<PluginInfo[]>('POST', '/api/plugins/rescan');
export const enablePlugin = (id: string, code: string) =>
  request<PluginInfo>('POST', `/api/plugins/${encodeURIComponent(id)}/enable`, {
    acknowledge_code: true,
    code,
  });
export const disablePlugin = (id: string) =>
  request<PluginInfo>('POST', `/api/plugins/${encodeURIComponent(id)}/disable`);

export interface CatalogEntry {
  id: string;
  name: string;
  url: string;
  auth: 'none' | 'token' | 'oauth';
  default_level: ToolLevel;
  trust_annotations: boolean;
  docs: string;
  setup_url: string | null;
  category: string;
  fields: { key: string; header: string }[];
  needs_totp: boolean;
}

export interface FromCatalog {
  catalog_id: string;
  id?: string;
  values?: Record<string, string>;
  code?: string;
}

export const listCatalog = () => request<CatalogEntry[]>('GET', '/api/mcp/catalog');
export const createFromCatalog = (body: FromCatalog) =>
  request<ServerInfo>('POST', '/api/mcp/servers/from-catalog', body);

export const listServers = () => request<ServerInfo[]>('GET', '/api/mcp/servers');
/** ``code`` (TOTP) is needed for stdio servers and for widening a server's levels (round 6, C3). */
export const createServer = (body: ServerInput, code?: string) =>
  request<ServerInfo>('POST', '/api/mcp/servers', { ...body, code });
/** Blank env/header values keep the stored ones while the server stays at the same place. */
export const updateServer = (body: ServerInput, code?: string) =>
  request<ServerInfo>('PUT', `/api/mcp/servers/${encodeURIComponent(body.id)}`, { ...body, code });
export const serverConfig = (id: string) =>
  request<ServerConfig>('GET', `/api/mcp/servers/${encodeURIComponent(id)}/config`);
export const deleteServer = (id: string) =>
  request<null>('DELETE', `/api/mcp/servers/${encodeURIComponent(id)}`);
export const refreshServer = (id: string) =>
  request<ServerInfo>('POST', `/api/mcp/servers/${encodeURIComponent(id)}/refresh`);
/** Switch off, close the connection and drop the OAuth sign-in; stored tokens stay. */
export const disconnectServer = (id: string) =>
  request<ServerInfo>('POST', `/api/mcp/servers/${encodeURIComponent(id)}/disconnect`);
/** Switch back on and read tools. ``code`` (TOTP) when the server is stdio, full or trusting. */
export const connectServer = (id: string, code?: string) =>
  request<ServerInfo>('POST', `/api/mcp/servers/${encodeURIComponent(id)}/connect`, { code });
export const startOAuth = (id: string) =>
  request<{ authorization_url: string }>(
    'POST',
    `/api/mcp/servers/${encodeURIComponent(id)}/oauth/start`,
  );

/** "KEY=value" lines to an object; blank lines and lines without "=" are ignored. */
export function parsePairs(text: string, separator = '='): Record<string, string> {
  const out: Record<string, string> = {};
  for (const line of text.split('\n')) {
    const at = line.indexOf(separator);
    if (at <= 0) continue;
    out[line.slice(0, at).trim()] = line.slice(at + separator.length).trim();
  }
  return out;
}
