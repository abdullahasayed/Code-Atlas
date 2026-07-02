import Breadcrumb from "./components/Breadcrumb";
import Canvas from "./components/Canvas";
import ExplainPanel from "./components/ExplainPanel";
import Progress from "./components/Progress";
import Sidebar from "./components/Sidebar";
import SourcePanel from "./components/SourcePanel";
import TopBar from "./components/TopBar";
import { StoreProvider } from "./state";

export default function App() {
  return (
    <StoreProvider>
      <div className="app">
        <TopBar />
        <Breadcrumb />
        <Sidebar />
        <Canvas />
        <div className="detail">
          <SourcePanel />
          <ExplainPanel />
        </div>
        <Progress />
      </div>
    </StoreProvider>
  );
}
