import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Layout } from "./components/Layout";
import { ToastProvider } from "./components/Toast";
import { AuditLogsPage } from "./features/admin/AuditLogsPage";
import { SettingsPage } from "./features/admin/SettingsPage";
import { TaskTypesPage } from "./features/admin/TaskTypesPage";
import { UsersAdminPage } from "./features/admin/UsersAdminPage";
import { WorkflowBuilderPage } from "./features/builder/WorkflowBuilderPage";
import { RunDetailPage } from "./features/runs/RunDetailPage";
import { RunsPage } from "./features/runs/RunsPage";
import { MyTasksPage } from "./features/tasks/MyTasksPage";
import { TaskDetailPage } from "./features/tasks/TaskDetailPage";
import { getAuthState } from "./hooks/useAuth";
import { AiPlaceholderPage } from "./pages/AiPlaceholderPage";
import { LoginPage } from "./pages/LoginPage";
import { PlatformPage } from "./pages/PlatformPage";
import { WorkflowsPage } from "./pages/WorkflowsPage";

const queryClient = new QueryClient();

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { token } = getAuthState();
  if (!token) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function RequireAdmin({ children }: { children: React.ReactNode }) {
  const { claims } = getAuthState();
  if (claims?.role !== "admin") return <Navigate to="/workflows" replace />;
  return <>{children}</>;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/platform" element={<PlatformPage />} />
            <Route
              element={
                <RequireAuth>
                  <Layout />
                </RequireAuth>
              }
            >
              <Route path="/" element={<Navigate to="/workflows" replace />} />
              <Route path="/workflows" element={<WorkflowsPage />} />
              <Route path="/workflows/:id" element={<WorkflowBuilderPage />} />
              <Route path="/runs" element={<RunsPage />} />
              <Route path="/runs/:id" element={<RunDetailPage />} />
              <Route path="/tasks" element={<MyTasksPage />} />
              <Route path="/tasks/:id" element={<TaskDetailPage />} />
              <Route path="/ai" element={<AiPlaceholderPage />} />
              <Route path="/admin/task-types" element={<RequireAdmin><TaskTypesPage /></RequireAdmin>} />
              <Route path="/admin/users" element={<RequireAdmin><UsersAdminPage /></RequireAdmin>} />
              <Route path="/admin/settings" element={<RequireAdmin><SettingsPage /></RequireAdmin>} />
              <Route path="/admin/audit" element={<RequireAdmin><AuditLogsPage /></RequireAdmin>} />
            </Route>
          </Routes>
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}
