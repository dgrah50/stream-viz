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
    const doc = context.state.doc;
    const pos = context.pos;

    // Exit early if schema isn't available or is empty
    if (!currentSchema || Object.keys(currentSchema).length === 0) {
      console.log("No schema available for autocompletion.");
      return null;
    }

    // Determine where the completion should start
    // If there's a word fragment before cursor, start there. Otherwise, start at cursor pos.
    const wordMatch = context.matchBefore(/\w*$/);
    const completionStartPos = wordMatch ? wordMatch.from : pos;

    // --- Priority 1: Column completion based on direct preceding context (`table.`) ---
    // This remains useful if users qualify columns, e.g., my_table.column_name
    const directTableContext = context.matchBefore(/(\w+)\s*\.\s*$/);
    if (directTableContext) {
      const potentialTableName =
        directTableContext.text.match(/(\w+)\s*\.\s*$/)?.[1];
      if (potentialTableName && currentSchema[potentialTableName]) {
        console.log(
          `Autocompleting columns for table (direct): ${potentialTableName}`
        );
        const columns = currentSchema[potentialTableName];
        const options = columns.map((col) => ({
          label: col,
          type: "property",
          boost: 100,
        }));
        return {
          from: completionStartPos, // Start replacing from the beginning of the word/cursor pos
          options: options,
          validFor: /^\w*$/, // Allow typing to refine
        };
      }
    }

    // --- Priority 2: Column completion based on looking *forward* for `FROM table(tableName)` ---
    const textBefore = doc.sliceString(0, pos);
    const textAfter = doc.sliceString(pos);

    // Heuristic: Check if we are likely in a SELECT list before the FROM clause
    const lastKeywordMatch = textBefore.match(
      /.*\b(SELECT|FROM|WHERE|GROUP|ORDER|JOIN|;|UPDATE|INSERT|DELETE)\b/i
    );
    const lastKeyword = lastKeywordMatch
      ? lastKeywordMatch[1].toUpperCase()
      : null;
    const lastKeywordIndex = lastKeywordMatch
      ? lastKeywordMatch.index ?? -1
      : -1;
    const directlyAfterCommaOrSelect = /(?:,\s*|\bSELECT\s+)$/i.test(
      textBefore
    ); // After comma or SELECT + space

    // Check if the last relevant keyword was SELECT, or if we are right after a comma/SELECT space.
    // AND ensure no FROM was found between that point and the cursor.
    const segmentAfterLastKeyword = textBefore.substring(
      lastKeywordIndex + (lastKeyword?.length || 0)
    );
    const isInPotentialSelectList =
      (lastKeyword === "SELECT" || directlyAfterCommaOrSelect) &&
      !/\bFROM\b/i.test(segmentAfterLastKeyword);

    if (isInPotentialSelectList) {
      // Look forward for the first `FROM table(tableName)` or `FROM tableName`
      // Match "FROM " then either "table(tableName)" or just "tableName"
      const fromMatch = textAfter.match(/\bFROM\s+(?:table\((\w+)\)|(\w+))\b/i); // Updated regex

      if (fromMatch) {
        // Check if there was a match
        // Extract table name from either the first or second capture group
        const tableName = fromMatch[1] || fromMatch[2]; // Updated extraction

        if (tableName && currentSchema[tableName]) {
          // Check if tableName is truthy and exists in schema
          console.log(
            `Autocompleting columns for table (forward): ${tableName}`
          );
          const columns = currentSchema[tableName];
          const options = columns.map((col) => ({
            label: col,
            type: "property",
            boost: 90,
          }));
          return {
            from: completionStartPos, // Start replacing from the beginning of the word/cursor pos
            options: options,
            validFor: /^\w*$/, // Allow typing to refine
          };
        } else if (tableName) {
          console.log(
            `Found table name "${tableName}" after FROM, but not in schema.`
          );
        } else {
          // This case should not happen if fromMatch is truthy, but good practice
          console.log("Found FROM clause, but couldn't extract table name.");
        }
      } else {
        // console.log("In select list, but no matching 'FROM table(...)' or 'FROM table' found after cursor.");
      }
    }

    // --- Priority 3: Table name completion ---
    // Suggest table names if not in a column context and after FROM/JOIN etc. or explicitly requested.
    const afterFromOrJoin = /\b(?:FROM|JOIN)\s+$/i.test(textBefore); // Cursor is right after "FROM " or "JOIN "

    // Suggest tables if explicitly asked, or after FROM/JOIN, or if starting a new word
    // where columns aren't expected.
    const shouldSuggestTables =
      (context.explicit ||
        afterFromOrJoin ||
        (!isInPotentialSelectList &&
          !directTableContext &&
          wordMatch &&
          wordMatch.from === wordMatch.to)) &&
      !isInPotentialSelectList &&
      !directTableContext;

    if (shouldSuggestTables) {
      console.log("Autocompleting table names...");
      const options = Object.keys(currentSchema).map((table) => ({
        label: table,
        type: "class",
        apply: `table(${table})`, // Insert the full `table(tableName)` syntax
        boost: 80,
      }));

      return {
        from: completionStartPos,
        options: options,
        validFor: /^\w*$/,
      };
    }

    // Optional: Add SQL keyword completion here if desired

    // No specific completion context found
    // console.log("No specific completion context found.");
    return null;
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
