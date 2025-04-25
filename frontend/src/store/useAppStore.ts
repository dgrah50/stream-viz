import { create } from "zustand";
import { QueryStatus, QueryStatusEnum } from "../constants/queryStatus";
import { MessageType } from "../constants/messageTypes";
import { WS_URL } from "../constants/websocket";

// Define the structure for the schema
export type Schema = Record<string, string[]> | null;

interface AppState {
  queryStatus: QueryStatus;
  isConnected: boolean;
  isConnecting: boolean;
  error: string | null;
  tableName: string | null;
  perspectiveUrl: string; // Derived from WS_URL
  socket: WebSocket | null;
  // Schema related state
  schema: Schema;
  schemaLoading: boolean;
  schemaError: string | null;
  // Reconnection state
  reconnectTimer: number | null;
}

interface AppActions {
  initWebSocket: () => void;
  sendMessage: (data: any) => void;
  startQuery: (sql: string) => void;
  stopQuery: () => void;
  setQueryStatus: (status: QueryStatus) => void;
  setError: (error: string | null) => void; // Helper action
  _setSocket: (socket: WebSocket | null) => void; // Internal helper
  _cleanupSocket: () => void; // Internal helper
  _scheduleReconnect: () => void; // Internal reconnection helper
  _clearReconnectTimer: () => void; // Internal reconnection helper
  // Schema action
  fetchSchema: () => Promise<void>;
}

// Helper to derive Perspective URL from WS URL
const getPerspectiveUrl = (wsUrl: string): string => {
  const url = new URL(wsUrl);
  // Assuming perspective runs on http/https on the same host/port
  const httpProto = url.protocol === "wss:" ? "https:" : "http:";
  // Assuming perspective is served at /perspective path, adjust if needed
  return `${httpProto}//${url.host}/perspective`;
};

export const useAppStore = create<AppState & AppActions>()((set, get) => ({
  // Initial State
  queryStatus: QueryStatusEnum.Idle,
  isConnected: false,
  isConnecting: false,
  error: null,
  tableName: null,
  perspectiveUrl: getPerspectiveUrl(WS_URL),
  socket: null,
  // Schema initial state
  schema: null,
  schemaLoading: false,
  schemaError: null,
  // Reconnection state
  reconnectTimer: null,

  // Internal Helper Actions
  _setSocket: (socket) => set({ socket }),

  _cleanupSocket: () => {
    const { socket, reconnectTimer } = get();
    if (socket) {
      console.log("Closing WebSocket connection (cleanup).");
      socket.onclose = null;
      socket.onerror = null;
      socket.close();
      set({
        socket: null,
        isConnected: false,
        isConnecting: false,
        queryStatus: QueryStatusEnum.Idle,
      });
    } else {
      set({ isConnecting: false });
    }
  },

  _clearReconnectTimer: () => {
    const { reconnectTimer } = get();
    if (reconnectTimer !== null) {
      window.clearTimeout(reconnectTimer);
      set({ reconnectTimer: null });
    }
  },

  _scheduleReconnect: () => {
    const { _clearReconnectTimer } = get();

    _clearReconnectTimer();

    const delay = 500; // Reconnect every 500ms
    console.log(`Scheduling reconnection attempt in ${delay}ms`);

    const timerId = window.setTimeout(() => {
      console.log("Attempting to reconnect...");
      set({ reconnectTimer: null });
      get().initWebSocket();
    }, delay);

    set({
      reconnectTimer: timerId,
    });
  },

  setError: (error) =>
    set({ error, queryStatus: QueryStatusEnum.Error, isConnecting: false }),

  // Public Actions
  initWebSocket: () => {
    const { isConnecting, _clearReconnectTimer } = get();

    if (isConnecting) {
      console.log("WebSocket initialization already in progress.");
      return;
    }

    get()._cleanupSocket();
    _clearReconnectTimer();

    console.log("Initializing WebSocket connection...");
    set({
      isConnecting: true,
      queryStatus: QueryStatusEnum.Connecting,
      error: null,
    });

    try {
      const newSocket = new WebSocket(WS_URL);

      newSocket.onopen = () => {
        console.log("WebSocket connection established.");
        _clearReconnectTimer();
        set({
          isConnected: true,
          isConnecting: false,
          queryStatus: QueryStatusEnum.Idle,
          error: null,
        });
      };

      newSocket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);
          console.log("WebSocket message received:", message);

          switch (message.type) {
            case MessageType.QueryStatus:
              const newStatus = message.payload.status as QueryStatus;
              set({ queryStatus: newStatus });
              if (message.payload.table_name) {
                set({ tableName: message.payload.table_name });
              }
              if (
                newStatus === QueryStatusEnum.Error &&
                message.payload.error
              ) {
                set({ error: message.payload.error });
              } else if (newStatus !== QueryStatusEnum.Error) {
                set({ error: null });
              }
              break;

            case MessageType.QuerySuccess:
              set({
                queryStatus: QueryStatusEnum.Success,
                error: null,
                tableName: message.payload.table_name,
              });
              break;

            case MessageType.QueryError:
              set({
                queryStatus: QueryStatusEnum.Error,
                error: message.payload.error || "Unknown query error",
                tableName: null,
              });
              break;

            case MessageType.QueryCancelled:
              set({
                queryStatus: QueryStatusEnum.Cancelled,
                error: null,
                tableName: null,
              });
              break;

            case MessageType.TableReady:
              console.log(
                "Table ready message received for table:",
                message.payload.table_name
              );
              set({
                queryStatus: QueryStatusEnum.Success,
                error: null,
                tableName: message.payload.table_name,
              });
              break;

            case MessageType.Error:
              console.error(
                "WebSocket general error message:",
                message.payload.error
              );
              set({
                error: message.payload.error || "Unknown server error",
                queryStatus: QueryStatusEnum.Error,
                tableName: null,
              });
              break;

            default:
              console.warn("Received unknown message type:", message.type);
          }
        } catch (e) {
          console.error("Failed to parse WebSocket message or handle it:", e);
          set({
            error: "Failed to process server message.",
            queryStatus: QueryStatusEnum.Error,
          });
        }
      };

      newSocket.onerror = (event) => {
        console.error("WebSocket error observed:", event);
        set({
          error: "WebSocket connection error.",
          isConnected: false,
          isConnecting: false,
          queryStatus: QueryStatusEnum.Error,
          socket: null,
          tableName: null,
        });

        // Try to reconnect on error
        get()._scheduleReconnect();
      };

      newSocket.onclose = (event) => {
        console.log(
          "WebSocket connection closed.",
          event.reason,
          `Code: ${event.code}`
        );
        const currentState = get();
        if (currentState.socket === newSocket) {
          const expectedClose = event.code === 1000 || event.code === 1005;
          let errorMsg = currentState.error;
          let status = currentState.queryStatus;

          if (!expectedClose && status !== QueryStatusEnum.Error) {
            errorMsg = `WebSocket closed unexpectedly (Code: ${event.code}). ${
              event.reason || ""
            }`.trim();
            status = QueryStatusEnum.Error;
          }

          set({
            isConnected: false,
            isConnecting: false,
            socket: null,
            tableName: null,
            error: errorMsg,
            queryStatus:
              status === QueryStatusEnum.Connecting
                ? QueryStatusEnum.Error
                : status,
          });

          // Attempt to reconnect if it wasn't an expected close
          if (!expectedClose) {
            get()._scheduleReconnect();
          }
        } else {
          console.log("onclose ignored, socket already cleaned up.");
        }
      };

      set({ socket: newSocket });
    } catch (err) {
      console.error("Failed to create WebSocket:", err);
      set({
        error: "Failed to initialize WebSocket connection.",
        isConnected: false,
        isConnecting: false,
        queryStatus: QueryStatusEnum.Error,
      });

      // Try to reconnect on initialization failure
      get()._scheduleReconnect();
    }
  },

  // Schema Action Implementation
  fetchSchema: async () => {
    if (get().schemaLoading) {
      console.log("Schema fetch already in progress.");
      return;
    }

    console.log("Fetching database schema...");
    set({ schemaLoading: true, schemaError: null });

    try {
      // TODO: Change to the actual backend URL
      const response = await fetch("http://localhost:8585/api/schema");

      if (!response.ok) {
        let errorMsg = `HTTP error! status: ${response.status}`;
        try {
          const errorData = await response.json();
          errorMsg = errorData.detail || errorMsg; // Use detail from FastAPI error if available
        } catch (jsonError) {
          // Ignore if response body is not JSON
        }
        throw new Error(errorMsg);
      }

      const fetchedSchema: Schema = (await response.json())?.data || {};

      set({ schema: fetchedSchema, schemaLoading: false });
    } catch (error: any) {
      console.error("Failed to fetch schema:", error);
      set({ schema: null, schemaLoading: false, schemaError: error.message });
    }
  },

  sendMessage: (data) => {
    const { socket, isConnected } = get();
    if (socket && isConnected) {
      try {
        const messageString = JSON.stringify(data);
        console.log("Sending WebSocket message:", messageString);
        socket.send(messageString);
      } catch (e) {
        console.error("Failed to send message:", e);
        set({
          error: "Failed to send message to server.",
          queryStatus: QueryStatusEnum.Error,
        });
      }
    } else {
      console.error("Cannot send message: WebSocket not connected.");
      set({
        error: "Cannot send message: Not connected to server.",
        queryStatus: QueryStatusEnum.Error,
      });
    }
  },

  startQuery: (sql) => {
    const { sendMessage, isConnected } = get();
    if (!isConnected) {
      console.warn("Cannot start query: WebSocket not connected.");
      set({
        error: "Not connected to server. Cannot start query.",
        queryStatus: QueryStatusEnum.Error,
      });
      return;
    }
    console.log("Starting query with SQL:", sql);
    set({ queryStatus: QueryStatusEnum.Running, error: null, tableName: null });
    sendMessage({
      type: MessageType.StartQuery,
      payload: { sql },
    });
  },

  stopQuery: () => {
    const { sendMessage, tableName, queryStatus, isConnected } = get();
    if (!isConnected) {
      console.warn("Cannot stop query: WebSocket not connected.");
      set({
        error: "Not connected to server. Cannot stop query.",
        queryStatus: QueryStatusEnum.Error,
      });
      return;
    }
    if (tableName) {
      console.log("Stopping query for table:", tableName);
      sendMessage({
        type: MessageType.StopQuery,
        payload: { query_id: tableName },
      });
      set({ queryStatus: QueryStatusEnum.Cancelled });
    } else {
      console.warn(
        "Cannot stop query: No running query or table name known.",
        `Status: ${queryStatus}`,
        `Table: ${tableName}`
      );
    }
  },

  setQueryStatus: (status) => {
    console.log("Manually setting query status to:", status);
    if (status === QueryStatusEnum.Error) {
      set({ queryStatus: status });
    } else {
      set({ queryStatus: status, error: null, tableName: null });
    }
  },
}));

export default useAppStore;
