import { Navigate, Route, Routes } from "react-router-dom";
import api from "./services/api";
import { useAsync } from "./services/useAsync";
import Navbar from "./components/Navbar";
import Dashboard from "./pages/Dashboard";
import GmailConnect from "./pages/GmailConnect";
import Customization from "./pages/Customization";
import Messages from "./pages/Messages";
import ModeratorDashboard from "./pages/ModeratorDashboard";

export default function App() {
  const authState = useAsync(() => api.getAuthStatus(), []);
  const auth = authState.data;

  async function setMockRole(role) {
    await api.setMockRole(role);
    authState.reload();
  }

  return (
    <>
      <Navbar auth={auth} onMockRole={api.setMockRole ? setMockRole : undefined} />
      <main>
        <Routes>
          <Route path="/" element={<Dashboard auth={auth} />} />
          <Route path="/messages" element={<Messages />} />
          <Route path="/customization" element={<Customization />} />
          <Route
            path="/gmail"
            element={
              <GmailConnect
                auth={auth}
                authLoading={authState.loading}
                authError={authState.error}
                reloadAuth={authState.reload}
              />
            }
          />
          <Route path="/moderator" element={<ModeratorDashboard auth={auth} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </>
  );
}
