import React, { useRef } from "react";
import "@finos/perspective-viewer-datagrid";
import "@finos/perspective-viewer-d3fc";
import "@finos/perspective-viewer/dist/css/themes.css";
import { usePerspective } from "../hooks/usePerspective";
import useAppStore from "../store/useAppStore";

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
    <div
      className="perspective-container"
      style={{ height: "500px", marginTop: "20px", position: "relative" }}
    >
      <h2>Real-time Data Visualization</h2>
      <div
        className="viewer-wrapper"
        style={{
          height: "calc(100% - 40px)",
          position: "relative",
          border: "1px solid #ccc",
          borderRadius: "4px",
          overflow: "hidden",
        }}
      >
        {showOverlay && (
          <div
            className="connection-overlay"
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              right: 0,
              bottom: 0,
              background: "rgba(0, 0, 0, 0.5)",
              color: "white",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              zIndex: 10,
              textAlign: "center",
            }}
          >
            <p>{overlayText}</p>
          </div>
        )}
        <perspective-viewer
          ref={viewerRef}
          style={{ height: "100%", width: "100%" }}
        ></perspective-viewer>
      </div>
    </div>
  );
};

export default PerspectiveViewer;
