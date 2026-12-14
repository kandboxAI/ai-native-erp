type DirectoryHandle = FileSystemDirectoryHandle & {
  values(): AsyncIterable<DirectoryHandle | FileSystemFileHandle>;
};

type FolderImport = {
  directories: string[];
  files: { file: File; folderPath: string; id?: string }[];
  skipped: number;
};

const documentTypes: Record<string, string> = {
  pdf: "application/pdf",
  doc: "application/msword",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xls: "application/vnd.ms-excel",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  ppt: "application/vnd.ms-powerpoint",
  pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  md: "text/markdown",
  txt: "text/plain",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  webp: "image/webp",
};

export const documentAccept = Object.keys(documentTypes).map(extension => `.${extension}`).join(",");

export function documentFile(file: File) {
  const extension = file.name.split(".").pop()?.toLowerCase() || "";
  if (!Object.hasOwn(documentTypes, extension)) return;
  const type = documentTypes[extension];
  if (!file.size || file.size > 20 * 1024 * 1024)
    throw new Error(`文件“${file.name}”必须非空且不超过 20 MB`);
  return new File([file], file.name, { type });
}

export const directoryPicker = (window as Window & {
  showDirectoryPicker?: () => Promise<DirectoryHandle>;
}).showDirectoryPicker?.bind(window);

export async function readFolderImport(source: DirectoryHandle | FileSystemDirectoryEntry) {
  const result: FolderImport = { directories: [], files: [], skipped: 0 };

  function addDirectory(path: string) {
    if (path.length > 1024 || result.directories.length >= 1000)
      throw new Error("一次最多导入 1000 个目录，目录路径不能超过 1024 字符");
    result.directories.push(path);
  }

  function addFile(raw: File, folderPath: string) {
    const file = documentFile(raw);
    if (!file) {
      result.skipped += 1;
      return;
    }
    if (result.files.length >= 200) throw new Error("一次最多导入 200 份文档");
    result.files.push({ file, folderPath });
  }

  async function walkHandle(handle: DirectoryHandle, path: string) {
    addDirectory(path);
    for await (const child of handle.values()) {
      if (child.kind === "directory") await walkHandle(child, `${path}/${child.name}`);
      else addFile(await child.getFile(), path);
    }
  }

  async function walkEntry(entry: FileSystemDirectoryEntry, path: string) {
    addDirectory(path);
    const reader = entry.createReader();
    // Chromium 可能分批返回目录内容，读到空批次才表示结束。
    let entries: FileSystemEntry[];
    do {
      entries = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
      for (const child of entries) {
        if (child.isDirectory) {
          await walkEntry(child as FileSystemDirectoryEntry, `${path}/${child.name}`);
        } else {
          const file = await new Promise<File>((resolve, reject) => (child as FileSystemFileEntry).file(resolve, reject));
          addFile(file, path);
        }
      }
    } while (entries.length);
  }

  if ("values" in source) await walkHandle(source, source.name);
  else await walkEntry(source, source.name);
  return result;
}
