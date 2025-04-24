import { createTheme } from "@mui/material";

// Apple-inspired monochrome theme
const theme = createTheme({
  palette: {
    mode: "light",
    primary: {
      main: "#333333",
    },
    secondary: {
      main: "#666666",
    },
    background: {
      default: "#ffffff",
      paper: "#f5f5f7",
    },
    text: {
      primary: "#1d1d1f",
      secondary: "#86868b",
    },
    error: {
      main: "#a51c30",
    },
  },
  typography: {
    fontFamily:
      '-apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Icons", "Helvetica Neue", Helvetica, Arial, sans-serif',
    h6: {
      fontWeight: 500,
      letterSpacing: "-0.02em",
    },
    caption: {
      fontWeight: 400,
    },
  },
  shape: {
    borderRadius: 4, // Much more subtle rounding
  },
  components: {
    MuiButton: {
      styleOverrides: {
        root: {
          textTransform: "none",
          borderRadius: 4,
          padding: "6px 16px",
          boxShadow: "none",
          "&:hover": {
            boxShadow: "none",
          },
        },
        contained: {
          boxShadow: "none",
          "&:hover": {
            boxShadow: "none",
          },
        },
        outlined: {
          borderWidth: 1,
        },
      },
    },
    MuiPaper: {
      styleOverrides: {
        root: {
          boxShadow: "none",
        },
      },
    },
  },
});

// Color constants that can be used outside of MUI components
export const colors = {
  header: "#1d1d1f",
  headerBorder: "#38383a",
  background: "#ffffff",
  backgroundSecondary: "#f5f5f7",
  buttonPrimary: "#333333",
  buttonPrimaryHover: "#555555",
  buttonDisabled: "#e6e6e6",
  textDisabled: "#999999",
  error: "#a51c30",
  errorHover: "#ca0b29",
  gutterBackground: "#f5f5f7",
  gutterBorder: "#e6e6e6",
  activeLine: "rgba(0, 0, 0, 0.04)",
  overlayBackground: "rgba(0, 0, 0, 0.2)",
  tableHeaderBackground: "#f5f5f7",
  tableCellBorder: "#e2e2e2",
  // Syntax highlighting colors
  syntaxKeyword: "#8250df", // purple
  syntaxString: "#0550ae", // blue
  syntaxNumber: "#0550ae", // blue
  syntaxComment: "#6e7781", // gray
  syntaxOperator: "#333333", // black
};

// Font settings
export const fonts = {
  body: '-apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Icons", "Helvetica Neue", Helvetica, Arial, sans-serif',
  code: "SF Mono, SFMono-Regular, ui-monospace, Menlo, Monaco, Consolas, monospace",
  codeFontSize: "14px",
};

export default theme;
