import { useEffect } from "react";
import PerspectiveViewer from "./components/PerspectiveViewer";
import QueryEditor from "./components/QueryEditor";
import useAppStore from "./store/useAppStore";
import { QueryStatusEnum } from "./constants/queryStatus";
import { Box, CssBaseline, Typography, ThemeProvider } from "@mui/material";
import { PanelGroup, Panel, PanelResizeHandle } from "react-resizable-panels";
import theme, { colors } from "./theme";
import "./App.css";

function App() {
  const {
    isConnected,
    queryStatus,
    tableName,
    initWebSocket,
    _cleanupSocket,
    schema,
    fetchSchema,
  } = useAppStore();

  // WebSocket initialization/cleanup
  useEffect(() => {
    initWebSocket();
    return () => {
      console.log("App component unmounting, cleaning up socket.");
      _cleanupSocket();
    };
  }, [initWebSocket, _cleanupSocket]);

  // Fetch schema when connected
  useEffect(() => {
    if (isConnected && schema === null) {
      console.log("Connected, fetching schema...");
      fetchSchema();
    }
  }, [isConnected, schema, fetchSchema]);

  const shouldPerspectiveConnect =
    isConnected && queryStatus === QueryStatusEnum.Success && !!tableName;

  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <Box
        sx={{
          display: "flex",
          flexDirection: "column",
          height: "100vh",
          width: "100vw",
          overflow: "hidden",
        }}
      >
        {/* App title bar */}
        <Box
          sx={{
            bgcolor: colors.header,
            color: "white",
            p: 1,
            display: "flex",
            alignItems: "center",
            borderBottom: `1px solid ${colors.headerBorder}`,
          }}
        >
          <Typography variant="h6" component="h1" sx={{ flexGrow: 1 }}>
            Stream-Viz
          </Typography>
          <Typography variant="caption" sx={{ opacity: 0.8 }}>
            {isConnected ? "Connected" : "Disconnected"}
            {queryStatus !== QueryStatusEnum.Idle && ` • ${queryStatus}`}
            {tableName && ` • Table: ${tableName}`}
          </Typography>
        </Box>

        {/* Main content with resizable panels */}
        <Box sx={{ flexGrow: 1, overflow: "hidden" }}>
          <PanelGroup direction="vertical">
            {/* Query editor panel */}
            <Panel defaultSize={40} minSize={20}>
              <QueryEditor />
            </Panel>

            {/* Resize handle */}
            <PanelResizeHandle className="resize-handle" />

            {/* Data viewer panel */}
            <Panel>
              {shouldPerspectiveConnect ? (
                <PerspectiveViewer />
              ) : (
                <Box
                  sx={{
                    display: "flex",
                    justifyContent: "center",
                    alignItems: "center",
                    height: "100%",
                    bgcolor: colors.backgroundSecondary,
                    color: "text.secondary",
                  }}
                >
                  <Typography variant="body2">
                    Perspective viewer inactive. Start a successful query to
                    view data.
                  </Typography>
                </Box>
              )}
            </Panel>
          </PanelGroup>
        </Box>
      </Box>
    </ThemeProvider>
  );
}

export default App;
