import React, { useEffect, useRef } from "react";
import PerspectiveViewer from "./components/PerspectiveViewer";
import StatusIndicator from "./components/StatusIndicator";
import { EditorView, basicSetup } from "codemirror";
import { sql } from "@codemirror/lang-sql";
import { EditorState } from "@codemirror/state";
import useAppStore from "./store/useAppStore";
import { QueryStatusEnum } from "./constants/queryStatus";
import "./App.css";

function App() {
  const {
    isConnected,
    queryStatus,
    error,
    perspectiveUrl,
    tableName,
    initWebSocket,
    startQuery,
    stopQuery,
    setQueryStatus,
    _cleanupSocket,
  } = useAppStore();

  const editorRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<EditorView | null>(null);

  useEffect(() => {
    initWebSocket();
    return () => {
      console.log("App component unmounting, cleaning up socket.");
      _cleanupSocket();
    };
  }, [initWebSocket, _cleanupSocket]);

  useEffect(() => {
    if (editorRef.current && !viewRef.current) {
      const savedSql =
        localStorage.getItem("sqlQuery") ||
        `-- Example: Stream ALL data from the 'reviews' table
SELECT * FROM reviews;

-- Example: Stream data WHERE rating > 4
-- SELECT * FROM reviews WHERE rating > 4;

-- Example: Tumbling window aggregation
-- SELECT window_start, count(*) AS num_reviews, avg(rating) AS avg_rating
-- FROM tumble(reviews, timestamp, '10s')
-- GROUP BY window_start;
`;

      const state = EditorState.create({
        doc: savedSql,
        extensions: [
          basicSetup,
          sql(),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) {
              localStorage.setItem("sqlQuery", update.state.doc.toString());
              if (queryStatus !== QueryStatusEnum.Idle) {
                console.log("SQL changed, resetting status to Idle.");
                setQueryStatus(QueryStatusEnum.Idle);
              }
            }
          }),
        ],
      });

      viewRef.current = new EditorView({
        state,
        parent: editorRef.current,
      });
    }

    return () => {
      if (viewRef.current) {
        viewRef.current.destroy();
        viewRef.current = null;
      }
    };
  }, [setQueryStatus, queryStatus]);

  const handleStartQuery = () => {
    if (!viewRef.current) return;
    const sqlText = viewRef.current.state.doc.toString().trim();
    if (!sqlText) {
      console.log("Query is empty, not starting.");
      return;
    }
    startQuery(sqlText);
  };

  const handleStopQuery = () => {
    stopQuery();
  };

  const isQueryRunningOrStarting =
    queryStatus === QueryStatusEnum.Running ||
    queryStatus === QueryStatusEnum.Connecting;

  const canStartQuery =
    isConnected &&
    !isQueryRunningOrStarting &&
    queryStatus !== QueryStatusEnum.Success &&
    queryStatus !== QueryStatusEnum.Cancelled;
  const canStopQuery = isConnected && isQueryRunningOrStarting;

  const shouldPerspectiveConnect =
    isConnected && queryStatus === QueryStatusEnum.Success && !!tableName;

  return (
    <div className="app-container">
      <header className="app-header">
        <h1>Streaming SQL Web Application</h1>
      </header>

      <main className="app-content">
        <StatusIndicator />

        <div className="query-editor-container">
          <div ref={editorRef} className="codemirror-editor"></div>
          <div className="query-buttons">
            <button
              onClick={handleStartQuery}
              disabled={!canStartQuery}
              className="start-button"
            >
              {queryStatus === QueryStatusEnum.Connecting ||
              queryStatus === QueryStatusEnum.Running
                ? "Starting..."
                : "Start Query"}
            </button>
            <button
              onClick={handleStopQuery}
              disabled={!canStopQuery}
              className="stop-button"
            >
              Stop Query
            </button>
          </div>
        </div>

        {shouldPerspectiveConnect ? (
          <PerspectiveViewer />
        ) : (
          <div>Perspective viewer inactive.</div>
        )}
      </main>

      <footer className="app-footer">
        <p>
          Status: {queryStatus} | Connection:{" "}
          {isConnected ? "Connected" : "Disconnected"} | Table:{" "}
          {tableName || "N/A"} | Error: {error || "None"}
        </p>
        <p style={{ fontSize: "0.8em", color: "#aaa" }}>
          Perspective URL: {perspectiveUrl || "N/A"}
        </p>
      </footer>
    </div>
  );
}

export default App;
