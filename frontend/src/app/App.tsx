import { Navigate, Route, Routes } from "react-router";
import { Toaster } from "@/components/ui/sonner";
import { RequirementsPage } from "@/requirements/RequirementsPage";
import { ResultsPage } from "@/results/ResultsPage";
import { ResumesPage } from "@/resumes/ResumesPage";
import { HomePage } from "@/session/HomePage";
import { SessionLayout } from "@/session/SessionLayout";
import { VacancyPage } from "@/vacancy/VacancyPage";

export function App() {
  return (
    <>
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/s/:sessionId" element={<SessionLayout />}>
          <Route index element={<Navigate to="vacancy" replace />} />
          <Route path="vacancy" element={<VacancyPage />} />
          <Route path="requirements" element={<RequirementsPage />} />
          <Route path="resumes" element={<ResumesPage />} />
          <Route path="results" element={<ResultsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <Toaster theme="light" position="top-right" offset={{ top: 74, right: 20 }} />
    </>
  );
}
