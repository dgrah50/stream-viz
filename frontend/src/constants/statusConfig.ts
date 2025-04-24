import { QueryStatus, QueryStatusEnum } from "./queryStatus";

export const statusColorMap: Record<QueryStatus, string> = {
  [QueryStatusEnum.Idle]: "grey",
  [QueryStatusEnum.Connecting]: "orange",
  [QueryStatusEnum.Running]: "blue",
  [QueryStatusEnum.Success]: "green",
  [QueryStatusEnum.Error]: "red",
  [QueryStatusEnum.Cancelled]: "darkgrey",
};

export const statusTextMap: Record<QueryStatus, string> = {
  [QueryStatusEnum.Idle]: "Idle - Ready for query",
  [QueryStatusEnum.Connecting]: "Connecting to server...",
  [QueryStatusEnum.Running]: "Query running...",
  [QueryStatusEnum.Success]: "Query finished successfully",
  [QueryStatusEnum.Error]: "Query failed",
  [QueryStatusEnum.Cancelled]: "Query cancelled",
};
