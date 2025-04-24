import { useEffect, useRef } from "react";
import { EditorView, basicSetup } from "codemirror";
import { sql } from "@codemirror/lang-sql";
import { EditorState } from "@codemirror/state";
import {
  autocompletion,
  CompletionContext,
  CompletionResult,
} from "@codemirror/autocomplete";
import useAppStore, { Schema } from "../store/useAppStore";
import { QueryStatusEnum } from "../constants/queryStatus";
import { Box, Button, Stack } from "@mui/material";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import StopIcon from "@mui/icons-material/Stop";
import { colors, fonts } from "../theme";

const QueryEditor = () => {
  const {
    isConnected,
    queryStatus,
    startQuery,
    stopQuery,
    setQueryStatus,
    schema,
    schemaLoading,
    schemaError,
  } = useAppStore();

  const editorRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<EditorView | null>(null);

  const sqlCompletionSource = (
    context: CompletionContext
  ): CompletionResult | null => {
    const currentSchema = useAppStore.getState().schema;

    if (!currentSchema) {
      console.log("No schema available for autocompletion.");
      return null;
    }

    const word = context.matchBefore(/\w*$/);
    if (!word || (word.from === word.to && !context.explicit)) {
      return null;
    }

    let options = [];

    const tableContext = context.matchBefore(/\w+\.$/);

    if (tableContext) {
      const tableName = tableContext.text.slice(0, -1);
      const columns = currentSchema[tableName];

      if (columns) {
        console.log(`Autocompleting columns for table: ${tableName}`);
        options = columns.map((col) => ({
          label: col,
          type: "property",
          boost: 99,
        }));
        return {
          from: word.from,
          options: options,
          validFor: /^\w*$/,
        };
      }
    }

    console.log("Autocompleting table names...");
    options = Object.keys(currentSchema).map((table) => ({
      label: table,
      type: "class",
    }));

    return {
      from: word.from,
      options: options,
      validFor: /^\w*$/,
    };
  };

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
          autocompletion({ override: [sqlCompletionSource] }),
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
  }, [queryStatus, setQueryStatus, schema, sqlCompletionSource]);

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
    queryStatus === QueryStatusEnum.Connecting ||
    queryStatus === QueryStatusEnum.Success;

  const canStartQuery =
    isConnected &&
    !isQueryRunningOrStarting &&
    queryStatus !== QueryStatusEnum.Cancelled;
  const canStopQuery = isConnected && isQueryRunningOrStarting;

  return (
    <Box
      sx={{
        display: "flex",
        flexDirection: "column",
        height: "100%",
        position: "relative",
        bgcolor: colors.background,
      }}
    >
      {/* Editor container */}
      <Box
        ref={editorRef}
        sx={{
          flexGrow: 1,
          overflow: "auto",
          "& .cm-editor": {
            height: "100%",
            fontFamily: fonts.code,
            fontSize: fonts.codeFontSize,
          },
          "& .cm-gutters": {
            backgroundColor: colors.gutterBackground,
            borderRight: `1px solid ${colors.gutterBorder}`,
          },
          "& .cm-activeLineGutter": {
            backgroundColor: colors.gutterBorder,
          },
          "& .cm-activeLine": {
            backgroundColor: colors.activeLine,
          },
        }}
      />

      {/* Button controls */}
      <Stack
        direction="row"
        spacing={1}
        sx={{
          position: "absolute",
          bottom: 12,
          right: 12,
          zIndex: 10,
        }}
      >
        <Button
          variant="contained"
          size="small"
          startIcon={<PlayArrowIcon />}
          onClick={handleStartQuery}
          disabled={!canStartQuery}
          color="primary"
          sx={{
            bgcolor: canStartQuery
              ? colors.buttonPrimary
              : colors.buttonDisabled,
            color: canStartQuery ? "#ffffff" : colors.textDisabled,
            "&:hover": {
              bgcolor: colors.buttonPrimaryHover,
            },
          }}
        >
          {isQueryRunningOrStarting ? "Starting..." : "Run"}
        </Button>
        <Button
          variant="outlined"
          size="small"
          startIcon={<StopIcon />}
          onClick={handleStopQuery}
          disabled={!canStopQuery}
          sx={{
            borderColor: canStopQuery ? colors.error : colors.buttonDisabled,
            color: canStopQuery ? colors.error : colors.textDisabled,
            "&:hover": {
              borderColor: colors.errorHover,
              bgcolor: `rgba(${parseInt(
                colors.error.slice(1, 3),
                16
              )}, ${parseInt(colors.error.slice(3, 5), 16)}, ${parseInt(
                colors.error.slice(5, 7),
                16
              )}, 0.04)`,
            },
          }}
        >
          Stop
        </Button>
      </Stack>
    </Box>
  );
};

export default QueryEditor;
