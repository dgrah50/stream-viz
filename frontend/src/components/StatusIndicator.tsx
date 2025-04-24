import React from "react";
import useAppStore from "../store/useAppStore";
import { statusColorMap, statusTextMap } from "../constants/statusConfig";
import styles from "./StatusIndicator.module.css";

const StatusIndicator: React.FC = () => {
  const { isConnected, queryStatus, error: errorMessage } = useAppStore();

  const getConnectionStatusColor = () => {
    return isConnected ? "green" : "red";
  };

  const queryColor = statusColorMap[queryStatus] || "grey";
  const queryText = statusTextMap[queryStatus] || "Unknown";

  return (
    <div className={styles["status-indicator"]}>
      <div className={styles["status-item"]}>
        <span className={styles["status-label"]}>Connection:</span>
        <span
          className={styles["status-value"]}
          style={{ color: getConnectionStatusColor() }}
        >
          {isConnected ? "Connected" : "Disconnected"}
        </span>
      </div>
      <div className={styles["status-item"]}>
        <span className={styles["status-label"]}>Query Status:</span>
        <span className={styles["status-value"]} style={{ color: queryColor }}>
          {queryText}
        </span>
      </div>
      {errorMessage && (
        <div className={styles["error-message"]}>
          <span className={styles["error-icon"]}>⚠️</span>
          <span>{errorMessage}</span>
        </div>
      )}
    </div>
  );
};

export default StatusIndicator;
