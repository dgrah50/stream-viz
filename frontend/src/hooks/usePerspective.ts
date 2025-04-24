import { useCallback, useRef } from "react";
import perspective, { Client, Table } from "@finos/perspective";
import { HTMLPerspectiveViewerElement } from "@finos/perspective-viewer";
import useAppStore from "../store/useAppStore";
// Ensure necessary styles/elements are imported if not handled globally
// import "@finos/perspective-viewer-datagrid";
// import "@finos/perspective-viewer-d3fc";
// import "@finos/perspective-viewer/dist/css/themes.css";

// Removed: interface UsePerspectiveProps { ... }

// Removed arguments from hook definition
export const usePerspective = () => {
  const websocketUrl = useAppStore((state) => state.perspectiveUrl);
  const isConnected = useAppStore((state) => state.isConnected);
  const tableName = useAppStore((state) => state.tableName);

  const websocketRef = useRef<Client | null>(null);
  const tableRef = useRef<Table | null>(null);
  const hasSetupRef = useRef(false);

  const viewerRef = useCallback(
    async (element: HTMLPerspectiveViewerElement | null) => {
      if (
        element &&
        !hasSetupRef.current &&
        isConnected &&
        websocketUrl &&
        tableName
      ) {
        hasSetupRef.current = true;
        try {
          await customElements.whenDefined("perspective-viewer");
          const socket = await perspective.websocket(websocketUrl);
          websocketRef.current = socket;
          const tbl = await socket.open_table(tableName);
          tableRef.current = tbl;
          await element.load(tbl);
          await element.restore({
            plugin: "Datagrid",
            settings: true,
            theme: "material-dark",
          });
        } catch (err) {
          console.error("Error setting up Perspective viewer:", err);
          if (element) {
            element.innerHTML =
              '<p style="color: red; padding: 10px;">Error loading data.</p>';
          }
          websocketRef.current?.terminate();
          tableRef.current = null;
        }
      } else if (!element && hasSetupRef.current) {
        hasSetupRef.current = false;
        tableRef.current?.delete();
        websocketRef.current?.terminate();
        tableRef.current = null;
        websocketRef.current = null;
      }
    },
    [websocketUrl, isConnected, tableName]
  );

  return viewerRef;
};
