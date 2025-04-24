export enum QueryStatusEnum {
  Idle = "Idle",
  Running = "Running",
  Success = "Success",
  Error = "Error",
  Cancelled = "Cancelled",
  Connecting = "Connecting", // Added based on existing logic, might need review
}

export type QueryStatus = `${QueryStatusEnum}`;
