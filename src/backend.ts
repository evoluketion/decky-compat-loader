import { call } from "@decky/api";

export type ComponentKey = "proton" | "turnip" | "lepton14";

export interface Release {
  tag: string;
  version: string;
  name: string;
  prerelease: boolean;
  published: string | null;
  page: string;
  asset: string;
  size: number;
}

export interface Installed {
  version: string;
  name: string;
  path: string;
}

export interface Progress {
  stage: "downloading" | "verifying" | "installing" | "done" | "cancelled" | "error";
  done: number;
  total: number;
}

// Something outside the plugin the component needs, such as a Steam app.
export interface Prerequisite {
  label: string;
  installed: boolean;
  url: string;
}

export interface ComponentState {
  key: ComponentKey;
  label: string;
  repo: string;
  target: string;
  installed: Installed[];
  current: string | null;
  latest: Release | null;
  update_available: boolean;
  latest_installed: boolean;
  allow_prerelease: boolean;
  error: string | null;
  busy: boolean;
  progress: Progress | null;
  prerequisite: Prerequisite | null;
}

export type State = Record<ComponentKey, ComponentState>;

export const getState = () => call<[], State>("get_state");
export const checkUpdates = () => call<[], State>("check_updates");
export const setAllowPrerelease = (key: ComponentKey, value: boolean) =>
  call<[ComponentKey, boolean], State>("set_allow_prerelease", key, value);
export const install = (key: ComponentKey) => call<[ComponentKey], State>("install", key);
export const removeOldVersions = (key: ComponentKey) =>
  call<[ComponentKey], State>("remove_old_versions", key);
export const cancelInstall = (key: ComponentKey) => call<[ComponentKey], State>("cancel_install", key);

export interface AppRelease extends Release {
  digest: string | null;
}

export interface AppState {
  id: string;
  key: string;
  name: string;
  repo: string;
  pattern: string;
  dir: string;
  path: string;
  // "current" means the file on disk is the one this plugin installed
  status: "missing" | "current" | "unknown";
  current: string | null;
  latest: AppRelease | null;
  update_available: boolean;
  allow_prerelease: boolean;
  error: string | null;
  busy: boolean;
  progress: Progress | null;
}

export interface AppsState {
  default_dir: string;
  apps: AppState[];
}

export interface AppsResult {
  error: string | null;
  state: AppsState;
}

export interface Preview {
  error: string | null;
  release: AppRelease | null;
}

export const getAppsState = () => call<[], AppsState>("get_apps_state");
export const previewApp = (repo: string, pattern: string, allowPrerelease = false) =>
  call<[string, string, boolean], Preview>("preview_app", repo, pattern, allowPrerelease);
export const addApp = (repo: string, pattern: string, name: string, folder: string) =>
  call<[string, string, string, string], AppsResult>("add_app", repo, pattern, name, folder);
export const editApp = (id: string, repo: string, pattern: string) =>
  call<[string, string, string], AppsResult>("edit_app", id, repo, pattern);
export const removeApp = (id: string, deleteFiles: boolean) =>
  call<[string, boolean], AppsResult>("remove_app", id, deleteFiles);
export const setAndroidDir = (folder: string) => call<[string], AppsResult>("set_android_dir", folder);
export const setAppPrerelease = (id: string, value: boolean) =>
  call<[string, boolean], AppsState>("set_app_prerelease", id, value);
export const installApp = (id: string) => call<[string], AppsState>("install_app", id);
export const cancelApp = (id: string) => call<[string], AppsState>("cancel_app", id);
