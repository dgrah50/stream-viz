import React from "react";
import "@finos/perspective-viewer-datagrid";
import "@finos/perspective-viewer-d3fc";
import "@finos/perspective-viewer/dist/css/themes.css";
import { usePerspective } from "../hooks/usePerspective";
import useAppStore from "../store/useAppStore";
import { Box } from "@mui/material";
import { colors, fonts } from "../theme";

const PerspectiveViewer: React.FC = () => {
  const {
    isConnected,
    perspectiveUrl: websocketUrl,
    tableName,
    queryStatus,
  } = useAppStore();

  const viewerRef = usePerspective();

  const showOverlay = !isConnected || !tableName || queryStatus !== "Success";

  let overlayText = "Loading...";
  if (!isConnected) {
    overlayText = "Waiting for server connection...";
  } else if (queryStatus !== "Success") {
    overlayText = "Waiting for query success...";
  } else if (!tableName) {
    overlayText = "Submit a query to start streaming...";
  }

  return (
    <Box
      sx={{
        width: "100%",
        height: "100%",
        position: "relative",
        overflow: "hidden",
        bgcolor: colors.backgroundSecondary,
      }}
    >
      {showOverlay && (
        <Box
          sx={{
            position: "absolute",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            bgcolor: colors.overlayBackground,
            color: colors.header,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 10,
            textAlign: "center",
            backdropFilter: "blur(5px)",
            fontFamily: fonts.body,
            fontSize: "14px",
            fontWeight: 400,
          }}
        >
          {overlayText}
        </Box>
      )}
      <perspective-viewer
        ref={viewerRef}
        style={{ height: "100%", width: "100%" }}
      ></perspective-viewer>
    </Box>
  );
};

export default PerspectiveViewer;
