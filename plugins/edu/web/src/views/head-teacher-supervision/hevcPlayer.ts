import type { HlsErrorInfo } from "./hls";

/**
 * H.265(HEVC) 回放的**浏览器软解**通道。
 *
 * 为什么需要它：本部署大华 ICC 的设备录像是 H.265，而 Chrome/Edge 的 MSE
 * 只认 HEVC 的**硬件解码**，没有硬解就报 `bufferAddCodecError`，画面永远出不来；
 * 装「HEVC 视频扩展」也没用（那是给系统播放器用的软解，浏览器 MSE 不走它）。
 *
 * 这条路改用 h265web.js：把 HEVC 解码器编译成 WebAssembly，在浏览器里**软解**
 * H.265 后直接渲染到 canvas，绕开 MSE 的硬解限制。
 *
 * 实测（1080p / 25fps / H.265 Level 4.1 真实录像）：
 * - 无头 Edge 首帧渲染成功，画面清晰；
 * - 不加 COOP/COEP 时自动降级单线程，仍可实时解码；
 * - CPU 约 41% 单个逻辑核心。
 *
 * 代价：SDK 约 4.8MB（wasm 3.7MB），所以**只在 H.265 真的解不了时才按需加载**。
 */

/** 可选 SDK 由部署方在同源 edu-hevc-sdk/ 目录提供。 */
const SDK_BASE = new URL(
  import.meta.env.BASE_URL + "edu-hevc-sdk/", window.location.origin
).href;
const SDK_ENTRY = new URL("h265web.js", SDK_BASE).href;
const WASM_JS = new URL("h265web_wasm.js", SDK_BASE).href;
const WASM_BINARY = new URL("h265web_wasm.wasm", SDK_BASE).href;

export interface HevcPlayerHandle {
  /** 释放解码器与 canvas；切流 / 关闭弹窗时必须调用，否则 WASM 实例会泄漏。 */
  destroy: () => void;
  /** 恢复播放（SDK 的 play()）。 */
  play: () => void;
  /** 暂停（SDK 的 pause()），画面停在当前帧。 */
  pause: () => void;
  /** 是否正在播放；SDK 查询失败时退回本地跟踪的状态。 */
  isPlaying: () => boolean;
}

export interface HevcPlayerOptions {
  /** 致命错误；结构与 hls.js 通道一致，UI 复用同一套展示。 */
  onError?: (error: hlsErrorInfoOrHevc) => void;
  /** 首帧渲染成功（软解真正跑起来了）。 */
  onReady?: () => void;
  /** 播放进度（秒，相对当前流起点）；驱动自定义进度条。 */
  onPlayTime?: (pts: number) => void;
  /** 播放到流末尾。 */
  onFinish?: () => void;
}

type hlsErrorInfoOrHevc = HlsErrorInfo;

/** SDK 返回的播放器实例（只声明用到的部分）。 */
interface HevcSdkPlayer {
  build: (config: Record<string, unknown>) => void;
  load_media: (url: string) => void;
  release: () => void;
  play: () => void;
  pause: () => void;
  isPlaying: () => boolean;
  on_ready_show_done_callback?: () => void;
  on_error_callback?: (error: unknown) => void;
  on_play_time?: (pts: number) => void;
  on_play_finished?: () => void;
}

type HevcSdkFactory = () => HevcSdkPlayer;

function getSdkFactory(): HevcSdkFactory | null {
  return (
    (window as unknown as { H265webjsPlayer?: HevcSdkFactory })
      .H265webjsPlayer ?? null
  );
}

let sdkPromise: Promise<HevcSdkFactory> | null = null;

/**
 * 按需加载 h265web.js（仅首次进 H.265 回放时触发）。
 * 重复调用复用同一个 Promise，不会重复注入脚本。
 */
export function loadHevcSdk(): Promise<HevcSdkFactory> {
  if (sdkPromise) return sdkPromise;
  sdkPromise = new Promise<HevcSdkFactory>((resolve, reject) => {
    const existing = getSdkFactory();
    if (existing) {
      resolve(existing);
      return;
    }
    const script = document.createElement("script");
    script.src = SDK_ENTRY;
    script.async = true;
    script.onload = () => {
      const factory = getSdkFactory();
      if (factory) resolve(factory);
      else reject(new Error("h265web.js 加载后未暴露播放器入口"));
    };
    script.onerror = () => reject(new Error(`加载 ${SDK_ENTRY} 失败`));
    document.head.appendChild(script);
  }).catch((error) => {
    sdkPromise = null;
    throw error;
  });
  return sdkPromise;
}

/** 浏览器是否具备 WASM 软解的基本条件。 */
export function canSoftDecodeHevc(): boolean {
  return import.meta.env.VITE_EDU_HEVC_SOFTWARE_DECODER === "true" &&
    typeof WebAssembly === "object";
}

/** 把 SDK 的错误对象翻译成和 hls.js 通道一致的中文提示。 */
function describeHevcError(error: unknown): HlsErrorInfo {
  const raw = (error ?? {}) as {
    type?: string;
    code?: string;
    message?: string;
    cause?: { status?: number; code?: string };
  };
  const code = raw.code || "";
  const message = raw.message || JSON.stringify(error);
  const status = raw.cause?.status;

  if (code.includes("MANIFEST") || code.includes("HTTP_ERROR")) {
    return {
      brief: "回放列表拉取失败",
      detail: message,
      hint: status
        ? `网关返回 HTTP ${status}，多为回放地址里的 token 已过期，重新查询一次录像即可。`
        : "请确认流媒体网关地址可达，并重新查询录像以刷新回放地址。",
    };
  }
  if (code.includes("FRAG") || code.includes("SEGMENT")) {
    return {
      brief: "回放分片下载失败",
      detail: message,
      hint: "网络中断或回放地址已过期，重新查询录像后重试。",
    };
  }
  if (code.includes("DECODE") || code.includes("WASM")) {
    return {
      brief: "H.265 软解失败",
      detail: message,
      hint: "该录像的编码超出软解支持范围（如 10bit / 过高档位），或浏览器内存不足。",
    };
  }
  return {
    brief: "H.265 软解播放失败",
    detail: message,
  };
}

let seq = 0;

/** 前置校验失败时的空句柄：接口齐全但什么都不做，调用方无需判空。 */
function noopHandle(): HevcPlayerHandle {
  return {
    destroy: () => {},
    play: () => {},
    pause: () => {},
    isPlaying: () => false,
  };
}

/**
 * 在 `container` 里软解播放 HLS 回放流。
 *
 * SDK 是往容器里塞 canvas，**不是** `<video>`，所以调用方要给一个空的 div。
 */
export async function attachHevcPlayer(
  container: HTMLElement,
  url: string,
  options: HevcPlayerOptions = {},
): Promise<HevcPlayerHandle> {
  if (!canSoftDecodeHevc()) {
    options.onError?.({
      brief: "H.265 软解未启用",
      detail: "需要部署兼容的软解 SDK 并启用 WebAssembly。",
      hint: "使用支持 HEVC 的浏览器，或请管理员部署已获许可的解码器。",
    });
    return noopHandle();
  }

  let factory: HevcSdkFactory;
  try {
    factory = await loadHevcSdk();
  } catch (error) {
    options.onError?.({
      brief: "软解组件加载失败",
      detail: error instanceof Error ? error.message : String(error),
      hint: `请确认站点静态资源 ${SDK_BASE} 下三个 SDK 文件已部署。`,
    });
    return noopHandle();
  }

  // SDK 通过 player_id 找容器（getElementById），且 canvas 的 id 由它派生
  // （`${player_id}_canvas`）。seek 会重建实例，因此**每次挂载都必须换新 id**：
  // 复用旧 id 会让「刚 release 的旧实例」与「新实例」撞名，旧实例的异步任务
  // 会拿到新实例的 canvas/box，导致画面黑屏与 `reading 'emit'` 空指针报错。
  const playerId = `hevc-player-${++seq}`;
  container.id = playerId;
  // 标记当前流的序号与就绪状态，供联调 / 自动化测试判断「新流是否已出帧」。
  container.dataset.hevcStream = String(seq);
  delete container.dataset.hevcReady;

  // 按容器实际宽度算 16:9 高度，避免 canvas 留黑边。
  const width = Math.max(container.clientWidth || 0, 640);
  const height = Math.round((width * 9) / 16);

  let released = false;
  let locallyPlaying = true;
  const player = factory();
  player.on_ready_show_done_callback = () => {
    if (released) return;
    // 给容器打标记，方便联调与自动化测试确认「首帧真的渲染了」。
    container.dataset.hevcReady = "1";
    options.onReady?.();
  };
  player.on_error_callback = (error) => {
    if (released) return;
    options.onError?.(describeHevcError(error));
  };
  player.on_play_time = (pts) => {
    if (released) return;
    if (typeof pts === "number" && pts >= 0) options.onPlayTime?.(pts);
  };
  player.on_play_finished = () => {
    if (released) return;
    locallyPlaying = false;
    options.onFinish?.();
  };

  try {
    player.build({
      player_id: playerId,
      base_url: SDK_BASE,
      wasm_js_uri: WASM_JS,
      wasm_wasm_uri: WASM_BINARY,
      width,
      height,
      color: "#07131e",
      auto_play: true,
      ignore_audio: false,
    });
    player.load_media(url);
  } catch (error) {
    released = true;
    try {
      player.release();
    } catch {
      // 初始化中断后仍需释放已创建的解码资源。
    }
    options.onError?.({
      brief: "软解播放器初始化失败",
      detail: error instanceof Error ? error.message : String(error),
    });
    return noopHandle();
  }

  const safeCall = (action: () => void) => {
    if (released) return;
    try {
      action();
    } catch {
      // SDK 在特定状态下抛错不该带崩 UI；状态以本地跟踪为准。
    }
  };

  return {
    destroy: () => {
      if (released) return;
      released = true;
      try {
        player.release();
      } catch {
        // 释放失败也要清掉 canvas，避免残留画面。
      }
      if (container.id === playerId) container.innerHTML = "";
    },
    play: () => {
      locallyPlaying = true;
      safeCall(() => player.play());
    },
    pause: () => {
      locallyPlaying = false;
      safeCall(() => player.pause());
    },
    isPlaying: () => {
      if (released) return false;
      try {
        return Boolean(player.isPlaying());
      } catch {
        return locallyPlaying;
      }
    },
  };
}
