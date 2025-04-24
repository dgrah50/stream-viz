export enum MessageType {
  // Client -> Server
  StartQuery = "start_query",
  StopQuery = "stop_query",

  // Server -> Client
  QueryStatus = "query_status", // Updates on status change (Running, Success, Error, Cancelled)
  QuerySuccess = "query_success", // Final success state with table name
  QueryError = "query_error", // Final error state with error message
  QueryCancelled = "query_cancelled", // Confirmation of cancellation
  TableReady = "table_ready", // Indicates perspective table is ready for connection
  Error = "error", // General server-side errors not tied to a specific query
}
