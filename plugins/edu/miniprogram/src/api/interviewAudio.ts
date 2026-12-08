/** 选择已有录音并读取实际时长；不伪造文件格式或时长。 */
export type LocalAudio = {
  path: string;
  duration_ms: number;
  file_id?: string;
  file_name?: string;
  content_type?: string;
};
const types: Record<string, string> = {
  mp3: "audio/mpeg",
  wav: "audio/wav",
  m4a: "audio/mp4",
  aac: "audio/aac",
  webm: "audio/webm",
};
/** 微信录音结束事件可能返回带小数的毫秒数，接口要求整数毫秒。 */
export function recordingDurationMs(value: number, maximum = 3600000): number {
  if (!Number.isFinite(value) || value <= 0 || value > maximum)
    throw new Error("录音时长无效或超过允许时长，请重新录制或选择文件");
  return Math.max(1, Math.round(value));
}
export async function chooseInterviewAudio(): Promise<LocalAudio | null> {
  const file = await new Promise<{
    path: string;
    name: string;
    size: number;
  } | null>((resolve, reject) => {
    const options = {
      count: 1,
      type: "file" as const,
      extension: Object.keys(types),
      success: (result: {
        tempFiles: { path: string; name: string; size: number }[];
      }) => resolve(result.tempFiles[0] || null),
      fail: (error: { errMsg?: string }) =>
        error.errMsg?.includes("cancel")
          ? resolve(null)
          : reject(new Error("无法选择录音文件，请重试")),
    };
    // #ifdef MP-WEIXIN
    uni.chooseMessageFile(options);
    // #endif
    // #ifdef H5
    uni.chooseFile({
      ...options,
      type: "all",
      success: (result) => {
        const raw = Array.isArray(result.tempFiles)
          ? result.tempFiles[0]
          : result.tempFiles;
        const path = Array.isArray(result.tempFilePaths)
          ? result.tempFilePaths[0]
          : result.tempFilePaths;
        if (!raw || !path) {
          resolve(null);
          return;
        }
        resolve({
          path,
          size: raw.size,
          name: "name" in raw ? String(raw.name) : path.split("/").pop() || "",
        });
      },
    });
    // #endif
  });
  if (!file) return null;
  const extension = file.name.split(".").pop()?.toLowerCase() || "";
  if (!types[extension]) throw new Error("支持 MP3、WAV、M4A、AAC、WEBM 录音");
  if (!file.size || file.size > 50 * 1024 * 1024)
    throw new Error("录音文件须大于0且不超过50MB");
  const duration_ms = await new Promise<number>((resolve, reject) => {
    const audio = uni.createInnerAudioContext();
    let completed = false;
    const finish = (duration?: number) => {
      if (completed) return;
      completed = true;
      clearTimeout(timeout);
      clearInterval(interval);
      audio.destroy();
      if (!duration || duration > 3600000)
        reject(new Error("无法读取时长或录音超过60分钟，请转换为 MP3 后重试"));
      else resolve(duration);
    };
    const inspect = () => {
      if (Number.isFinite(audio.duration) && audio.duration > 0)
        finish(audio.duration * 1000);
    };
    const interval = setInterval(inspect, 200);
    const timeout = setTimeout(() => finish(), 10000);
    audio.onCanplay(inspect);
    audio.onError(() => finish());
    audio.src = file.path;
  });
  return {
    path: file.path,
    duration_ms: recordingDurationMs(duration_ms),
    file_name: file.name,
    content_type: types[extension],
  };
}
