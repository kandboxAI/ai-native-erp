import Hls from "hls.js";

/**
 * 把（可能是 HLS m3u8 的）视频地址挂到 `<video>` 上播放，返回可解的句柄。
 *
 * 为什么需要它：大华 ICC 的实时流和录像回放都是 HLS（`.m3u8`），而
 * **Chrome / Edge / Firefox 都不原生支持 HLS，只有 Safari 能直接播**。
 * 所以必须经 hls.js 用 MSE 解封装再喂给 video，
 * 否则 `<video src="xxx.m3u8">` 只会静默失败、画面永远出不来。
 */
export interface HlsPlayerHandle {
  /** 销毁播放器并释放媒体元素，组件卸载/切流时必须调用。 */
  destroy: () => void;
}

/** 播放失败的原因。`brief` 给用户看，`detail` 给排查用。 */
export interface HlsErrorInfo {
  /** 简短中文原因，例如「取流地址超时」。 */
  brief: string;
  /** 原始错误细节（hls.js 的 `data.details` / `data.type`），排查时看这个。 */
  detail: string;
  /** 针对性建议（怎么修 / 找谁），有则一并显示。 */
  hint?: string;
}

export interface HlsPlayerOptions {
  /** 致命错误回调；调用方据此把画面切成「离线」并把 `brief` 显示出来。 */
  onError?: (error: HlsErrorInfo) => void;
  /**
   * 首个分片真正出画（`<video>` 触发 playing）。
   *
   * 为什么不用 `MANIFEST_PARSED`：那只能说明「播放列表拿到了」，H.265
   * 这类解码器被拒的流照样能过；只有 `playing` 才代表画面真的出来了。
   * 出不了画的场景由 `onError` 兜底关闭加载态。
   */
  onPlaying?: () => void;
}

const NATIVE_HLS_TYPE = "application/vnd.apple.mpegurl";
/** hls.js `isSupported()` 探测用的典型 H.264+AAC 组合。 */
const H264_AAC_TYPE = 'video/mp4; codecs="avc1.42E01E,mp4a.40.2"';
/**
 * H.265(HEVC) 的典型 MIME。设备录像实测是 H.265，而 Chrome 的 MSE
 * 默认不带 HEVC 解码器（需要平台硬解支持），所以要单独探。
 */
const HEVC_MIME_CANDIDATES = [
  'video/mp4; codecs="hvc1.1.6.L93.B0"',
  'video/mp4; codecs="hev1.1.6.L93.B0"',
];

/** 当前浏览器的播放能力与最终会走哪条路径。 */
export interface PlaybackSupport {
  /** 是否有 MediaSource（MSE）。 */
  hasMse: boolean;
  /** MSE 是否声明支持 H.264（大华流就是这个编码）。 */
  hasH264: boolean;
  /** 是否原生支持 HLS（仅 Safari / iOS）。 */
  nativeHls: boolean;
  /** 实际会采用的播放路径。 */
  mode: "mse" | "native" | "unsupported";
}

/**
 * 探测当前浏览器能不能播这套流。
 *
 * 实测教训：WorkBuddy 内置预览等部分 Chromium 不带 H.264 解码器，
 * `Hls.isSupported()` 为 false，代码若继续把 m3u8 交给 `<video>`，
 * 浏览器会报 `PipelineStatus::DEMUXER_ERROR_COULD_NOT_OPEN`，
 * 卡片上只剩一句没头没尾的「浏览器不支持该视频格式」。
 * 提前探出来就能直接告诉用户「换 Chrome/Edge」。
 */
export function probePlaybackSupport(): PlaybackSupport {
  const nativeHls = Boolean(
    document.createElement("video").canPlayType(NATIVE_HLS_TYPE),
  );

  let hasMse = false;
  let hasH264 = false;
  const mediaSource = (
    window as unknown as { MediaSource?: typeof MediaSource }
  ).MediaSource;
  if (mediaSource && typeof MediaSource.isTypeSupported === "function") {
    hasMse = true;
    hasH264 = MediaSource.isTypeSupported(H264_AAC_TYPE);
  }

  // 注意顺序：能用 MSE 就优先 hls.js（Chrome/Edge/Firefox/Safari 桌面版都行），
  // 只有 MSE 不可用时才退回原生 HLS（iOS Safari）。
  const mode: PlaybackSupport["mode"] = Hls.isSupported()
    ? "mse"
    : nativeHls
      ? "native"
      : "unsupported";

  return { hasMse, hasH264, nativeHls, mode };
}

/** 把探测结果压成一行可显示的文本，例如「MSE ✓ · H.264 ✗ · 原生HLS ✗」。 */
export function formatPlaybackSupport(support: PlaybackSupport): string {
  const mark = (value: boolean) => (value ? "✓" : "✗");
  return [
    `MSE ${mark(support.hasMse)}`,
    `H.264 ${mark(support.hasH264)}`,
    `原生HLS ${mark(support.nativeHls)}`,
  ].join(" · ");
}

/**
 * 当前浏览器能不能解 H.265(HEVC)。
 *
 * 实测教训：本平台**设备录像**是 H.265 + AAC（实时流反而是 H.264），
 * 而 Chrome 的 MSE 不带 HEVC 解码器，于是 hls.js 在建 SourceBuffer 时
 * 直接报 `bufferAddCodecError`，页面上只剩一句莫名其妙的「解码错误」。
 * 提前探出来才能给出"换浏览器 / 让管理员改码流"这种有用的提示。
 */
export function probeHevcSupport(): boolean {
  const video = document.createElement("video");
  const supported = (type: string): boolean => {
    if (
      typeof MediaSource !== "undefined" &&
      typeof MediaSource.isTypeSupported === "function" &&
      MediaSource.isTypeSupported(type)
    ) {
      return true;
    }
    return video.canPlayType(type) !== "";
  };
  return HEVC_MIME_CANDIDATES.some(supported);
}

/** 探测某个具体 codec 字符串（如 `hvc1.1.6.L123.B0`）能否被 MSE 解码。 */
function isCodecSupported(codec: string): boolean {
  const type = `video/mp4; codecs="${codec}"`;
  if (
    typeof MediaSource !== "undefined" &&
    typeof MediaSource.isTypeSupported === "function" &&
    MediaSource.isTypeSupported(type)
  ) {
    return true;
  }
  return document.createElement("video").canPlayType(type) !== "";
}

/**
 * 从高到低逐级探 HEVC level，定位本机硬解上限。
 * 实测踩坑：装了「HEVC 视频扩展」后 `isTypeSupported` 会**假支持**——
 * 低位档（L93）报支持，但 Chrome/Edge 的 MSE 只认**硬件解码**，
 * GPU 没有 HEVC 硬解、或硬解档位低于流的档位（本部署录像实测 L4.1），
 * 真正建 SourceBuffer 时照样被拒。所以必须拿**真实 codec 字符串**去测。
 */
const HEVC_LEVEL_PROBES: Array<{ code: string; label: string }> = [
  { code: "hvc1.1.6.L180.B0", label: "6.0" },
  { code: "hvc1.1.6.L153.B0", label: "5.1" },
  { code: "hvc1.1.6.L150.B0", label: "5.0" },
  { code: "hvc1.1.6.L123.B0", label: "4.1" },
  { code: "hvc1.1.6.L120.B0", label: "4.0" },
  { code: "hvc1.1.6.L93.B0", label: "3.1" },
  { code: "hvc1.1.6.L60.B0", label: "2.0" },
];

function probeHevcMaxLevel(): string | null {
  for (const probe of HEVC_LEVEL_PROBES) {
    if (isCodecSupported(probe.code)) return probe.label;
  }
  return null;
}

/** 从浏览器抛出的错误消息里提取 codecs 字符串，如 `hvc1.1.6.L123.B0`。 */
function extractCodecFromMessage(message: string | undefined): string | null {
  if (!message) return null;
  const quoted = /codecs="([^"]+)"/.exec(message);
  if (quoted) return quoted[1];
  return /(hvc1|hev1|avc1|mp4a)\.[\w.]+/.exec(message)?.[0] ?? null;
}

/** `bufferAddCodecError` 的针对性诊断：用真实 codec 测 + 报本机硬解上限。 */
function describeCodecFailure(message: string | undefined): string {
  const codec = extractCodecFromMessage(message);
  if (codec && (codec.startsWith("hvc1") || codec.startsWith("hev1"))) {
    if (isCodecSupported(codec)) {
      return "浏览器声称支持该 HEVC 编码但解码器初始化失败，多为解码资源被其它视频页占用，关闭后重试。";
    }
    const needMatch = /L(\d+)/.exec(codec);
    const need = needMatch ? (Number(needMatch[1]) / 30).toFixed(1) : "?";
    const maxLevel = probeHevcMaxLevel();
    const cap = maxLevel
      ? `本机硬解只到 Level ${maxLevel}`
      : "本机没有 HEVC 硬解能力";
    return `该录像为 H.265 Level ${need}，${cap}（装了「HEVC 扩展」不等于有硬解，Chrome/Edge 只认硬件解码）。可换带较新显卡/核显的设备，或改用 Safari（macOS/iOS）；也可请管理员把摄像机主码流改为 H.264 根治。`;
  }
  return "回放流的编码当前浏览器无法解码（本部署设备录像实测为 H.265）。可换带 HEVC 硬解的浏览器/设备（Safari、较新显卡的 Chrome/Edge），或请管理员把摄像机主码流改为 H.264 根治。";
}

/**
 * hls.js 的 `details` → 简短中文原因。
 * 这些字符串来自 hls.js 的 `ErrorDetails`，是稳定值，可以按名匹配。
 */
const HLS_DETAIL_LABELS: Record<string, string> = {
  manifestLoadError: "取流地址不可达",
  manifestLoadTimeOut: "取流地址超时",
  manifestParsingError: "播放列表格式异常",
  manifestIncompatibleCodecsError: "浏览器不支持该编码",
  levelLoadError: "码流加载失败",
  levelLoadTimeOut: "码流加载超时",
  levelParsingError: "码流解析失败",
  levelEmptyError: "码流为空",
  fragLoadError: "视频分片下载失败",
  fragLoadTimeOut: "视频分片下载超时",
  fragParsingError: "视频分片解析失败",
  bufferAddCodecError: "视频编码当前浏览器无法解码",
  bufferAppendError: "视频缓冲写入失败",
  bufferAppendTimeout: "视频缓冲写入超时",
  bufferStalledError: "画面卡住（缓冲耗尽）",
  bufferSeekOverHole: "播放位置越界",
  internalException: "播放器内部异常",
  keyLoadError: "加密密钥加载失败",
};

/** 把 hls.js 的致命错误翻译成「人话 + 原始细节 + 可执行建议」。 */
function describeHlsError(data: {
  type?: string;
  details?: string;
  // hls.js 的 ErrorData.err 实测是 `{ message: string }` 而非真正的 Error，
  // 所以这里按鸭子类型收，只取 message。
  err?: { message?: string } | Error | DOMException | null;
}): HlsErrorInfo {
  const details = data.details || "";
  const type = data.type || "";
  let brief = HLS_DETAIL_LABELS[details];
  let hint: string | undefined;
  if (details === "bufferAddCodecError") {
    // MSE 建解码器被拒，要用报错里带出的真实 codec 去测（低位档会假支持）。
    hint = describeCodecFailure(data.err?.message);
  } else if (!brief) {
    if (type === Hls.ErrorTypes.NETWORK_ERROR) brief = "网络错误";
    else if (type === Hls.ErrorTypes.MEDIA_ERROR) brief = "解码错误";
    else brief = "播放失败";
  }
  return { brief, detail: details || type || "unknown", hint };
}

/**
 * `<video>` 自身的 `error` 事件（hls.js 已接管后一般走不到，兜底用）。
 * `MediaError.code` 见 https://developer.mozilla.org/docs/Web/API/MediaError
 */
export function describeMediaError(
  error: MediaError | null | undefined,
): HlsErrorInfo {
  const code = error?.code ?? 0;
  const labels: Record<number, string> = {
    1: "播放被中断",
    2: "网络中断",
    3: "视频解码失败",
    4: "浏览器不支持该视频格式",
  };
  const pipeline = /PipelineStatus::[A-Z_]+/.exec(error?.message || "")?.[0];
  return {
    brief: labels[code] || "播放失败",
    detail: pipeline || error?.message || `MediaError(code=${code})`,
  };
}

export function attachHlsPlayer(
  video: HTMLVideoElement,
  url: string,
  options: HlsPlayerOptions = {},
): HlsPlayerHandle {
  const detachNative = () => {
    video.removeAttribute("src");
    video.load();
  };

  // 「出画」只报一次：后续 seek / 卡顿恢复还会再触发 playing，不该反复回调。
  let playingNotified = false;
  const onPlayingEvent = () => {
    if (playingNotified) return;
    playingNotified = true;
    options.onPlaying?.();
  };
  video.addEventListener("playing", onPlayingEvent);
  const stopPlayingWatch = () => {
    video.removeEventListener("playing", onPlayingEvent);
  };

  // 首选 hls.js（MSE）：Chrome / Edge / Firefox / 桌面 Safari 都支持。
  if (Hls.isSupported()) {
    const hls = new Hls({ enableWorker: true });
    let networkRetried = false;

    hls.on(Hls.Events.ERROR, (_event, data) => {
      if (!data.fatal) return;
      // ICC 的直播流起流慢，第一次网络错误先重试一次，避免刚开页就闪「离线」。
      if (!networkRetried && data.type === Hls.ErrorTypes.NETWORK_ERROR) {
        networkRetried = true;
        hls.startLoad();
        return;
      }
      options.onError?.(describeHlsError(data));
      hls.destroy();
      // hls.destroy() 会摘掉 video 的 src，但不会动我们自己挂的监听。
      stopPlayingWatch();
    });

    hls.loadSource(url);
    hls.attachMedia(video);
    return {
      destroy: () => {
        stopPlayingWatch();
        hls.destroy();
      },
    };
  }

  // MSE 不可用：只有原生 HLS（iOS Safari）还能救。
  if (video.canPlayType(NATIVE_HLS_TYPE)) {
    video.src = url;
    return {
      destroy: () => {
        stopPlayingWatch();
        detachNative();
      },
    };
  }

  // 都不行：别再把 m3u8 硬塞给 <video>（那只会换来一句 DEMUXER_ERROR），
  // 直接给出明确结论和出路。
  stopPlayingWatch();
  options.onError?.({
    brief: "当前浏览器缺少视频解码器",
    detail: `MSE 与原生 HLS 均不可用，请改用 Chrome / Edge 打开（${formatPlaybackSupport(
      probePlaybackSupport(),
    )}）`,
  });
  return {
    destroy: () => {
      detachNative();
    },
  };
}
