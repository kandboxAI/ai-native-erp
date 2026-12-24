import Axios, {
  type AxiosInstance,
  type AxiosRequestConfig,
  type CustomParamsSerializer
} from "axios";
import type {
  PureHttpError,
  RequestMethods,
  PureHttpResponse,
  PureHttpRequestConfig
} from "./types.d";
import { stringify } from "qs";
import { message } from "@/utils/message";
import { $t, transformI18n } from "@/plugins/i18n";
import { getToken, formatToken } from "@/utils/auth";
import { useUserStoreHook } from "@/store/modules/user";
import { prepareListRequest, recordListResponse } from "@/utils/listState";

// 相关配置请参考：www.axios-js.com/zh-cn/docs/#axios-request-config-1
const defaultConfig: AxiosRequestConfig = {
  // 请求超时时间
  timeout: 10000,
  headers: {
    Accept: "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "X-Requested-With": "XMLHttpRequest"
  },
  // 数组格式参数序列化（https://github.com/axios/axios/issues/5142）
  paramsSerializer: {
    serialize: stringify as unknown as CustomParamsSerializer
  }
};

/** 请求白名单，放置一些不需要`token`的接口（通过设置请求白名单，防止`token`过期后再请求造成的死循环问题） */
const WHITE_LIST = [
  "/refresh-token",
  "/login",
  "/api/auth/login",
  "/api/auth/refresh",
  "/api/auth/captcha"
];

function isWhiteListUrl(url?: string): boolean {
  if (!url) return false;
  const pathname = url.split("?")[0];
  return (
    WHITE_LIST.some(entry => pathname.endsWith(entry)) ||
    pathname.includes("/api/auth/employee-qr-login/")
  );
}

function getHttpStatus(error: unknown): number | undefined {
  return (error as { response?: { status?: number } })?.response?.status;
}

function setAuthorizationHeader(
  config: PureHttpRequestConfig,
  accessToken: string
): void {
  const value = formatToken(accessToken);
  if (!config.headers) {
    config.headers = { Authorization: value };
    return;
  }
  const headers = config.headers as {
    set?: (name: string, value: string) => void;
    [key: string]: unknown;
  };
  if (typeof headers.set === "function") {
    headers.set("Authorization", value);
    return;
  }
  headers.Authorization = value;
}

function extractBearerToken(
  headers?: PureHttpRequestConfig["headers"]
): string | undefined {
  if (!headers) return undefined;
  const headerMap = headers as {
    get?: (name: string) => unknown;
    [key: string]: unknown;
  };
  const raw =
    typeof headerMap.get === "function"
      ? headerMap.get("Authorization")
      : (headerMap.Authorization ?? headerMap.authorization);
  if (typeof raw !== "string") return undefined;
  const match = /^Bearer\s+(.+)$/i.exec(raw.trim());
  return match?.[1];
}

function expireLoginSession(): void {
  useUserStoreHook().logOut();
  message(transformI18n($t("login.pureLoginExpired")), {
    type: "warning"
  });
}

class PureHttp {
  constructor() {
    this.httpInterceptorsRequest();
    this.httpInterceptorsResponse();
  }

  /** 初始化配置对象 */
  private static initConfig: PureHttpRequestConfig = {};

  /** 保存当前`Axios`实例对象 */
  private static axiosInstance: AxiosInstance = Axios.create(defaultConfig);

  /** 请求拦截 */
  private httpInterceptorsRequest(): void {
    PureHttp.axiosInstance.interceptors.request.use(
      async (config: PureHttpRequestConfig): Promise<any> => {
        // 优先判断post/get等方法是否传入回调，否则执行初始化设置等回调
        if (typeof config.beforeRequestCallback === "function") {
          config.beforeRequestCallback(config);
          return config;
        }
        if (PureHttp.initConfig.beforeRequestCallback) {
          PureHttp.initConfig.beforeRequestCallback(config);
          return config;
        }
        if (isWhiteListUrl(config.url)) return config;
        if (config._unauthorizedRetried && config._authAccessToken) {
          setAuthorizationHeader(config, config._authAccessToken);
          return config;
        }
        const data = getToken();
        if (!data) return config;
        if (Number(data.expires) > Date.now()) {
          setAuthorizationHeader(config, data.accessToken);
          config._authAccessToken = data.accessToken;
          config._authRefreshToken = data.refreshToken;
          config._authUserId = data.userId;
          return config;
        }
        if (!data.refreshToken) {
          if (getToken()?.accessToken === data.accessToken) {
            expireLoginSession();
          }
          throw new Error("缺少登录刷新凭据");
        }
        try {
          // The user store shares token rotation with desktop recovery.
          const res = await useUserStoreHook().handRefreshToken({
            refreshToken: data.refreshToken
          });
          const latest = getToken();
          setAuthorizationHeader(config, res.data.accessToken);
          config._authAccessToken = res.data.accessToken;
          config._authRefreshToken = latest?.refreshToken ?? data.refreshToken;
          config._authUserId = latest?.userId ?? data.userId;
          return config;
        } catch (error) {
          if (
            getHttpStatus(error) === 401 &&
            getToken()?.refreshToken === data.refreshToken
          ) {
            expireLoginSession();
          }
          // Reject waiting requests on failure; never leave them pending or log out for an outage.
          throw error;
        }
      },
      error => {
        return Promise.reject(error);
      }
    );
  }

  /** 响应拦截 */
  private httpInterceptorsResponse(): void {
    const instance = PureHttp.axiosInstance;
    instance.interceptors.response.use(
      (response: PureHttpResponse) => {
        recordListResponse(response);
        const $config = response.config;
        // 优先判断post/get等方法是否传入回调，否则执行初始化设置等回调
        if (typeof $config.beforeResponseCallback === "function") {
          $config.beforeResponseCallback(response);
          return response.data;
        }
        if (PureHttp.initConfig.beforeResponseCallback) {
          PureHttp.initConfig.beforeResponseCallback(response);
          return response.data;
        }
        return response.data;
      },
      async (error: PureHttpError) => {
        const $error = error;
        $error.isCancelRequest = Axios.isCancel($error);
        if ($error.isCancelRequest) return Promise.reject($error);

        const config = $error.config as PureHttpRequestConfig | undefined;
        if (
          $error.response?.status !== 401 ||
          !config ||
          isWhiteListUrl(config.url)
        ) {
          // 所有的响应异常 区分来源为取消请求/非取消请求
          return Promise.reject($error);
        }

        const sentAccessToken =
          config._authAccessToken ?? extractBearerToken(config.headers);
        const sentRefreshToken = config._authRefreshToken;
        const sentUserId = config._authUserId;
        const current = getToken();

        if (!sentAccessToken) {
          if (!current && useUserStoreHook().username) {
            expireLoginSession();
          }
          return Promise.reject($error);
        }
        if (!current) {
          return Promise.reject($error);
        }
        if (config._unauthorizedRetried) {
          if (current.accessToken === sentAccessToken) {
            expireLoginSession();
          }
          return Promise.reject($error);
        }
        if (current.accessToken !== sentAccessToken) {
          if (sentUserId && current.userId === sentUserId) {
            if (Number(current.expires) > Date.now()) {
              config._unauthorizedRetried = true;
              setAuthorizationHeader(config, current.accessToken);
              config._authAccessToken = current.accessToken;
              config._authRefreshToken = current.refreshToken;
              config._authUserId = current.userId;
              return instance.request(config);
            }
          } else {
            return Promise.reject($error);
          }
        }

        const refreshToken = current.refreshToken ?? sentRefreshToken;
        if (!refreshToken) {
          expireLoginSession();
          return Promise.reject($error);
        }

        try {
          const res = await useUserStoreHook().handRefreshToken({
            refreshToken
          });
          const latest = getToken();
          if (
            !latest ||
            (sentUserId && latest.userId && latest.userId !== sentUserId)
          ) {
            return Promise.reject($error);
          }
          const nextAccessToken = res.data?.accessToken || latest.accessToken;
          config._unauthorizedRetried = true;
          setAuthorizationHeader(config, nextAccessToken);
          config._authAccessToken = nextAccessToken;
          config._authRefreshToken = latest.refreshToken;
          config._authUserId = latest.userId ?? sentUserId;
          return instance.request(config);
        } catch (refreshError) {
          const refreshStatus = getHttpStatus(refreshError);
          const latest = getToken();
          if (
            refreshStatus === 401 &&
            latest &&
            (latest.refreshToken === refreshToken ||
              latest.accessToken === sentAccessToken)
          ) {
            expireLoginSession();
          }
          return Promise.reject($error);
        }
      }
    );
  }

  /** 通用请求工具函数 */
  public request<T>(
    method: RequestMethods,
    url: string,
    param?: AxiosRequestConfig,
    axiosConfig?: PureHttpRequestConfig
  ): Promise<T> {
    const config = {
      method,
      url,
      ...param,
      ...axiosConfig
    } as PureHttpRequestConfig;
    prepareListRequest(config);

    // 单独处理自定义请求/响应回调
    return new Promise((resolve, reject) => {
      PureHttp.axiosInstance
        .request(config)
        .then((response: undefined) => {
          resolve(response);
        })
        .catch(error => {
          reject(error);
        });
    });
  }

  /** 单独抽离的`post`工具函数 */
  public post<T, P>(
    url: string,
    params?: AxiosRequestConfig<P>,
    config?: PureHttpRequestConfig
  ): Promise<T> {
    return this.request<T>("post", url, params, config);
  }

  /** 单独抽离的`get`工具函数 */
  public get<T, P>(
    url: string,
    params?: AxiosRequestConfig<P>,
    config?: PureHttpRequestConfig
  ): Promise<T> {
    return this.request<T>("get", url, params, config);
  }
}

export const http = new PureHttp();

export function getHttpErrorMessage(
  error: unknown,
  fallback = "请求失败"
): string {
  if (error == null || typeof error !== "object") return fallback;
  const err = error as {
    message?: string;
    response?: { data?: { detail?: unknown; message?: unknown } };
  };
  const msg = err.response?.data?.message;
  if (typeof msg === "string" && msg.trim()) return msg;
  const detail = err.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length) {
    const text = detail
      .map((item: { msg?: string }) => item?.msg ?? "")
      .filter(Boolean)
      .join("; ");
    if (text) return text;
  }
  if (typeof err.message === "string" && err.message.trim()) return err.message;
  return fallback;
}
