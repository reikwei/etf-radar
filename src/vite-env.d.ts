/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 远程数据目录（如 https://raw.githubusercontent.com/<owner>/<repo>/data）；留空则读取本地 Mock */
  readonly VITE_DATA_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
