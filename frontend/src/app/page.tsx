'use client';

import React, { useState, useEffect, useRef } from 'react';
import { useAuth } from '@/lib/AuthContext';
import { isAuthConfigured, isMockAuth } from '@/lib/supabase';
import { documentApi, courseApi, tutorApi, quizApi, progressApi } from '@/lib/api';
import { 
  BookOpen, 
  FileText, 
  GraduationCap, 
  UploadCloud, 
  Search, 
  Sparkles, 
  ChevronRight, 
  CheckCircle, 
  AlertCircle, 
  Play, 
  Send, 
  LogOut, 
  TrendingUp, 
  File, 
  MessageSquare,
  Award,
  RefreshCw,
  Trash2
} from 'lucide-react';
import { MermaidChart } from '@/components/MermaidChart';
import type { CourseDetail, CourseItem, DocumentItem, LessonDetail, ProgressReport, Recommendation, SearchResult, QuizQuestion, QuizResult, TutorMessage } from '@/lib/types';

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'An unexpected error occurred.';
}


export default function Home() {
  const { user, loading, loginWithMock, signIn, signUp, logout } = useAuth();
  
  // Auth Form State
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [isSignUp, setIsSignUp] = useState(false);
  const [authError, setAuthError] = useState('');
  const [authLoading, setAuthLoading] = useState(false);

  // App Navigation state
  const [activeTab, setActiveTab] = useState<'library' | 'courses' | 'progress'>('library');
  const [selectedCourseId, setSelectedCourseId] = useState<string | null>(null);
  const [selectedLessonId, setSelectedLessonId] = useState<string | null>(null);

  // Document Library state
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadSuccess, setUploadSuccess] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [searching, setSearching] = useState(false);

  // Course planner state
  const [courses, setCourses] = useState<CourseItem[]>([]);
  const [coursePrompt, setCoursePrompt] = useState('');
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [generatingCourse, setGeneratingCourse] = useState(false);
  const [courseDetails, setCourseDetails] = useState<CourseDetail | null>(null);

  // Lesson reader state
  const [lessonDetails, setLessonDetails] = useState<LessonDetail | null>(null);
  const [lessonLoading, setLessonLoading] = useState(false);

  // Quiz state
  const [activeQuiz, setActiveQuiz] = useState<QuizQuestion[] | null>(null);
  const [quizAnswers, setQuizAnswers] = useState<Record<string, string>>({});
  const [quizSubmitted, setQuizSubmitted] = useState(false);
  const [quizResult, setQuizResult] = useState<QuizResult | null>(null);
  const [submittingQuiz, setSubmittingQuiz] = useState(false);

  // AI Tutor chat state
  const [tutorOpen, setTutorOpen] = useState(false);
  const [tutorMessages, setTutorMessages] = useState<TutorMessage[]>([]);
  const [tutorInput, setTutorInput] = useState('');
  const [tutorLoading, setTutorLoading] = useState(false);
  const chatEndRef = useRef<HTMLDivElement>(null);

  // Progress state
  const [progressReport, setProgressReport] = useState<ProgressReport>({ masteries: [], recent_attempts: [] });
  const [recommendation, setRecommendation] = useState<Recommendation | null>(null);

  // Fetch library data on active tab changes
  useEffect(() => {
    if (user) {
      fetchLibrary();
      fetchCourses();
      fetchProgress();
    }
  }, [user, activeTab]);

  // Polling for processing documents
  useEffect(() => {
    if (!user) return;
    const hasProcessing = documents.some(doc => ['queued', 'processing', 'retrying'].includes(doc.status));
    if (hasProcessing) {
      const interval = setInterval(() => {
        fetchLibrary();
      }, 5000);
      return () => clearInterval(interval);
    }
  }, [documents, user]);

  // Scroll chat to bottom
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [tutorMessages]);

  // Auto-fetch recommendation when course changes
  useEffect(() => {
    if (selectedCourseId) {
      progressApi.getRecommendation(selectedCourseId)
        .then(res => setRecommendation(res))
        .catch(err => console.error("Error fetching recommendation", err));
    }
  }, [selectedCourseId, quizResult]);

  // API fetches
  const fetchLibrary = async () => {
    try {
      const docs = await documentApi.list();
      setDocuments(docs);
    } catch (err) {
      console.error('Error fetching library', err);
    }
  };

  const handleDeleteDocument = async (docId: string, filename: string) => {
    if (!window.confirm(`Delete "${filename}"? This will remove all associated index data.`)) {
      return;
    }
    try {
      await documentApi.delete(docId);
      setSelectedDocIds(prev => prev.filter(id => id !== docId));
      await fetchLibrary();
    } catch (err: unknown) {
      alert(`Delete failed: ${errorMessage(err)}`);
    }
  };

  const fetchCourses = async () => {
    try {
      const list = await courseApi.list();
      setCourses(list);
    } catch (err) {
      console.error('Error fetching courses', err);
    }
  };

  const fetchProgress = async () => {
    try {
      const report = await progressApi.getReport();
      setProgressReport(report);
    } catch (err) {
      console.error('Error fetching progress report', err);
    }
  };

  // Auth operations
  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError('');
    setAuthLoading(true);

    try {
      if (isMockAuth) await loginWithMock(email, name || 'Learner');
      else if (!isAuthConfigured) throw new Error('Set Supabase URL and anon key in frontend/.env.local, then rebuild.');
      else if (isSignUp) await signUp(email, password, name || 'Learner');
      else await signIn(email, password);
    } catch (err: unknown) {
      setAuthError(errorMessage(err) || 'Auth action failed.');
    } finally {
      setAuthLoading(false);
    }
  };

  // Upload handler
  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!uploadFile) return;
    setUploading(true);
    setUploadSuccess(false);

    try {
      await documentApi.upload(uploadFile);
      setUploadSuccess(true);
      setUploadFile(null);
      fetchLibrary();
      // Reset input element
      const fileInput = document.getElementById('file-upload') as HTMLInputElement;
      if (fileInput) fileInput.value = '';
    } catch (err: unknown) {
      alert(`Upload failed: ${errorMessage(err)}`);
    } finally {
      setUploading(false);
    }
  };

  // Natural Language search
  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQuery.trim()) return;
    setSearching(true);

    try {
      const completedDocIds = documents
        .filter(d => d.status === 'completed')
        .map(d => d.id);
        
      if (completedDocIds.length === 0) {
        alert("Upload and process some documents first before searching.");
        return;
      }

      const results = await documentApi.search(searchQuery, completedDocIds);
      setSearchResults(results);
    } catch (err: unknown) {
      alert(`Search failed: ${errorMessage(err)}`);
    } finally {
      setSearching(false);
    }
  };

  // Course generation
  const handleGenerateCourse = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!coursePrompt.trim() || selectedDocIds.length === 0) {
      alert("Please provide a topic and select at least one document.");
      return;
    }
    setGeneratingCourse(true);

    try {
      const newCourse = await courseApi.generate(coursePrompt, selectedDocIds);
      setCoursePrompt('');
      setSelectedDocIds([]);
      fetchCourses();
      handleSelectCourse(newCourse.id);
    } catch (err: unknown) {
      alert(`Failed to generate course: ${errorMessage(err)}`);
    } finally {
      setGeneratingCourse(false);
    }
  };

  const handleSelectCourse = async (id: string) => {
    setSelectedCourseId(id);
    setSelectedLessonId(null);
    setLessonDetails(null);
    setActiveQuiz(null);
    setQuizResult(null);
    setTutorMessages([
      { role: 'assistant', content: "Hello! I am your AI study tutor. I can answer questions using the course material and show the retrieved source pages. What would you like to review?" }
    ]);
    
    try {
      const details = await courseApi.getDetails(id);
      setCourseDetails(details);
    } catch (err: unknown) {
      alert(`Error loading course: ${errorMessage(err)}`);
    }
  };

  const handleSelectLesson = async (lessonId: string) => {
    setSelectedLessonId(lessonId);
    setLessonLoading(true);
    setActiveQuiz(null);
    setQuizResult(null);
    
    try {
      const details = await courseApi.getLesson(lessonId);
      setLessonDetails(details);
    } catch (err: unknown) {
      alert(`Error loading lesson content: ${errorMessage(err)}`);
    } finally {
      setLessonLoading(false);
    }
  };

  // AI Tutor Send
  const handleSendTutor = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tutorInput.trim() || !selectedCourseId) return;

    const userMsg = tutorInput;
    setTutorInput('');
    setTutorMessages(prev => [...prev, { role: 'user', content: userMsg }]);
    setTutorLoading(true);

    try {
      const cleanHistory = tutorMessages.map(m => ({
        role: m.role,
        content: m.content
      }));
      
      const res = await tutorApi.chat(selectedCourseId, userMsg, cleanHistory);
      setTutorMessages(prev => [...prev, { role: 'assistant', content: res.response, citations: res.citations }]);
    } catch (err: unknown) {
      setTutorMessages(prev => [...prev, { role: 'assistant', content: `Sorry, I couldn't reach the backend AI model: ${errorMessage(err)}` }]);
    } finally {
      setTutorLoading(false);
    }
  };

  // Quiz submission
  const handleQuizSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedLessonId) return;
    setSubmittingQuiz(true);

    try {
      const result = await quizApi.submitAttempt(selectedLessonId, quizAnswers);
      setQuizResult(result);
      setQuizSubmitted(true);
      fetchProgress();
    } catch (err: unknown) {
      alert(`Failed to grade quiz: ${errorMessage(err)}`);
    } finally {
      setSubmittingQuiz(false);
    }
  };

  const handleToggleDocSelect = (id: string) => {
    if (selectedDocIds.includes(id)) {
      setSelectedDocIds(prev => prev.filter(dId => dId !== id));
    } else {
      setSelectedDocIds(prev => [...prev, id]);
    }
  };

  // Simple custom Markdown renderer
  const renderMarkdown = (text: string) => {
    if (!text) return null;
    
    // Split text by markdown code blocks
    const parts = text.split(/(```[\s\S]*?```)/g);
    
    const parseInlineStyles = (line: string) => {
      // Bold syntax: **text**
      const boldParts = line.split(/(\*\*.*?\*\*)/g);
      return boldParts.map((bPart, bIdx) => {
        if (bPart.startsWith('**') && bPart.endsWith('**')) {
          return <strong key={bIdx} className="font-semibold text-white">{bPart.slice(2, -2)}</strong>;
        }
        return bPart;
      });
    };

    return parts.map((part, idx) => {
      if (part.startsWith('```')) {
        const raw = part.slice(3, -3).trim();
        const lines = raw.split('\n');
        const lang = lines[0].trim().toLowerCase();
        
        if (lang === 'mermaid') {
          const chartCode = lines.slice(1).join('\n');
          return <MermaidChart key={idx} chart={chartCode} />;
        }

        const firstLine = lines[0].match(/^[a-zA-Z0-9_-]+$/) ? lines[0] : '';
        const code = firstLine ? lines.slice(1).join('\n') : lines.join('\n');
        return (
          <pre key={idx} className="bg-zinc-900/80 border border-zinc-800 rounded-xl p-4 my-4 font-mono text-sm overflow-x-auto text-indigo-300">
            <code>{code}</code>
          </pre>
        );
      }
      
      const lines = part.split('\n');
      return lines.map((line, lIdx) => {
        if (line.startsWith('# ')) {
          return <h1 key={lIdx} className="text-3xl font-extrabold text-white mt-6 mb-3 tracking-tight border-b border-zinc-800 pb-2">{line.substring(2)}</h1>;
        }
        if (line.startsWith('## ')) {
          return <h2 key={lIdx} className="text-2xl font-bold text-white mt-5 mb-2 tracking-tight">{line.substring(3)}</h2>;
        }
        if (line.startsWith('### ')) {
          return <h3 key={lIdx} className="text-xl font-semibold text-white mt-4 mb-2">{line.substring(4)}</h3>;
        }
        if (line.startsWith('- ') || line.startsWith('* ')) {
          return <li key={lIdx} className="ml-6 list-disc text-zinc-300 my-1">{parseInlineStyles(line.substring(2))}</li>;
        }
        if (line.trim() === '') {
          return <div key={lIdx} className="h-3" />;
        }
        return <p key={lIdx} className="text-zinc-300 my-3 leading-relaxed text-base">{parseInlineStyles(line)}</p>;
      });
    });
  };

  if (loading) {
    return (
      <div className="h-full flex items-center justify-center bg-zinc-950">
        <div className="text-center space-y-4">
          <div className="w-12 h-12 border-4 border-indigo-500 border-t-transparent rounded-full animate-spin mx-auto"></div>
          <p className="text-zinc-400 text-sm font-medium tracking-wide">Entering Learning Studio...</p>
        </div>
      </div>
    );
  }

  // Auth screen
  if (!user) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-zinc-950 p-6 relative overflow-hidden">
        {/* Decorative background glows */}
        <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-indigo-500/10 rounded-full blur-[120px] pointer-events-none"></div>
        <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-fuchsia-500/10 rounded-full blur-[120px] pointer-events-none"></div>

        <div className="w-full max-w-md glass-panel p-8 rounded-3xl shadow-2xl relative border border-zinc-800/80 animate-slide-in">
          <div className="text-center space-y-3 mb-8">
            <div className="w-12 h-12 bg-indigo-500/20 text-indigo-400 rounded-2xl flex items-center justify-center mx-auto border border-indigo-500/30 shadow-inner">
              <GraduationCap size={28} />
            </div>
            <h1 className="text-3xl font-extrabold text-white tracking-tight">AI Learning Studio</h1>
            <p className="text-zinc-400 text-sm">
              Convert notes into outlines, grounded tutor chat, and adaptive quizzes.
            </p>
          </div>

          <form onSubmit={handleAuthSubmit} className="space-y-4">
            <div className="space-y-1">
              <label htmlFor="display-name" className="text-xs font-semibold text-zinc-400 uppercase tracking-wider">Display Name</label>
              <input
                type="text"
                id="display-name"
                value={name}
                onChange={e => setName(e.target.value)}
                placeholder="Enter your name"
                className="w-full bg-zinc-900 border border-zinc-800 rounded-xl px-4 py-3 text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-all text-sm"
                required={isSignUp || isMockAuth}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="email" className="text-xs font-semibold text-zinc-400 uppercase tracking-wider">Email Address</label>
              <input
                type="email"
                id="email"
                value={email}
                onChange={e => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="w-full bg-zinc-900 border border-zinc-800 rounded-xl px-4 py-3 text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-all text-sm"
                required
              />
            </div>

            {!isMockAuth && <div className="space-y-1">
              <label htmlFor="password" className="text-xs font-semibold text-zinc-400 uppercase tracking-wider">Password</label>
              <input id="password" type="password" autoComplete={isSignUp ? 'new-password' : 'current-password'} value={password} onChange={e => setPassword(e.target.value)} required minLength={8} className="w-full bg-zinc-900 border border-zinc-800 rounded-xl px-4 py-3 text-zinc-100 focus:outline-none focus:border-indigo-500 text-sm" />
            </div>}

            {authError && !authError.includes('Supabase config is empty') && (
              <div className="bg-amber-500/10 border border-amber-500/20 text-amber-400 rounded-xl p-3 flex items-start gap-2.5 text-xs">
                <AlertCircle size={16} className="mt-0.5 shrink-0" />
                <span>{authError}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={authLoading}
              className="w-full bg-indigo-600 hover:bg-indigo-500 disabled:bg-indigo-800 text-white font-medium rounded-xl py-3 shadow-lg shadow-indigo-600/20 hover:shadow-indigo-600/30 transition-all text-sm cursor-pointer"
            >
              {authLoading ? 'Please wait...' : isMockAuth ? 'Enter Studio (Development Mode)' : isSignUp ? 'Create account' : 'Sign in'}
            </button>
          </form>
          {!isMockAuth && <button type="button" onClick={() => setIsSignUp(!isSignUp)} className="w-full mt-4 text-xs text-indigo-300 hover:text-indigo-200">{isSignUp ? 'Already have an account? Sign in' : 'New here? Create an account'}</button>}
          
          <div className="mt-6 text-center">
            <span className="text-xs text-zinc-500">
              {isMockAuth ? 'Development mock authentication is enabled.' : 'Secure sign-in is provided by Supabase Auth.'}
            </span>
          </div>
        </div>
      </div>
    );
  }

  // Dashboard Workspace
  return (
    <div className="h-screen flex bg-zinc-950 text-zinc-100 overflow-hidden">
      {/* LEFT SIDEBAR */}
      <aside className="w-64 border-r border-zinc-900 bg-zinc-900/30 flex flex-col justify-between shrink-0">
        <div className="p-6 space-y-8">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-indigo-600/10 text-indigo-400 rounded-xl flex items-center justify-center border border-indigo-500/20 shadow-inner">
              <GraduationCap size={22} />
            </div>
            <div>
              <h2 className="text-sm font-bold text-white tracking-wide">Learning Studio</h2>
              <span className="text-[10px] font-semibold uppercase tracking-wider text-emerald-400">Solo Developer</span>
            </div>
          </div>

          <nav className="space-y-1.5">
            <button
              onClick={() => { setActiveTab('library'); setSelectedCourseId(null); }}
              className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition-all ${
                activeTab === 'library' && !selectedCourseId
                  ? 'bg-indigo-600 text-white shadow-lg shadow-indigo-600/10'
                  : 'text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200'
              }`}
            >
              <FileText size={18} />
              <span>Document Library</span>
            </button>

            <button
              onClick={() => { setActiveTab('courses'); }}
              className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition-all ${
                activeTab === 'courses'
                  ? 'bg-indigo-600 text-white shadow-lg shadow-indigo-600/10'
                  : 'text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200'
              }`}
            >
              <BookOpen size={18} />
              <span>My Courses</span>
            </button>

            <button
              onClick={() => { setActiveTab('progress'); setSelectedCourseId(null); }}
              className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition-all ${
                activeTab === 'progress'
                  ? 'bg-indigo-600 text-white shadow-lg shadow-indigo-600/10'
                  : 'text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200'
              }`}
            >
              <TrendingUp size={18} />
              <span>Progress Analytics</span>
            </button>
          </nav>
        </div>

        {/* User profile / Logout */}
        <div className="p-4 border-t border-zinc-900 bg-zinc-950/20 space-y-3">
          <div className="flex items-center gap-3 px-2">
            <div className="w-8 h-8 rounded-full bg-zinc-800 flex items-center justify-center text-indigo-400 font-bold border border-zinc-700">
              {user.email ? user.email[0].toUpperCase() : 'U'}
            </div>
            <div className="overflow-hidden">
              <p className="text-xs font-semibold text-white truncate">{user.full_name || 'Active User'}</p>
              <p className="text-[10px] text-zinc-500 truncate">{user.email}</p>
            </div>
          </div>
          <button
            onClick={logout}
            className="w-full flex items-center justify-center gap-2 py-2 rounded-xl text-xs font-medium text-red-400 hover:bg-red-500/10 hover:text-red-300 border border-transparent hover:border-red-500/10 transition-all cursor-pointer"
          >
            <LogOut size={14} />
            <span>Sign Out</span>
          </button>
        </div>
      </aside>

      {/* MAIN CONTENT AREA */}
      <main className="flex-1 flex flex-col overflow-hidden relative">
        {/* Background glow accent */}
        <div className="absolute top-0 right-0 w-80 h-80 bg-indigo-500/5 rounded-full blur-[100px] pointer-events-none"></div>

        {/* Active tab rendered content */}
        <div className="flex-1 overflow-y-auto p-8">
          
          {/* TAB 1: LIBRARY */}
          {activeTab === 'library' && !selectedCourseId && (
            <div className="max-w-4xl mx-auto space-y-8 animate-slide-in">
              <div className="flex items-end justify-between">
                <div>
                  <h1 className="text-3xl font-extrabold text-white tracking-tight">Study Document Library</h1>
                  <p className="text-zinc-400 text-sm mt-1">Upload and manage PDFs and notes to ground your learning courses.</p>
                </div>
              </div>

              {/* Upload Card */}
              <div className="glass-panel p-6 rounded-2xl border border-zinc-800 space-y-4">
                <h3 className="text-sm font-bold uppercase tracking-wider text-zinc-400">Upload Study Notes</h3>
                {uploadSuccess && <p role="status" className="text-xs text-emerald-400">Upload accepted. Processing status will update in your library.</p>}
                
                <form onSubmit={handleUpload} className="flex flex-col md:flex-row gap-4 items-stretch md:items-center">
                  <div className="flex-1 border-2 border-dashed border-zinc-800 hover:border-indigo-500/30 rounded-xl p-6 transition-all flex flex-col items-center justify-center text-center cursor-pointer relative bg-zinc-900/10">
                      <input
                      type="file"
                      id="file-upload"
                      aria-label="Upload a PDF, text, or Markdown study document"
                      accept=".pdf,.txt,.md"
                      onChange={e => setUploadFile(e.target.files?.[0] || null)}
                      className="absolute inset-0 opacity-0 cursor-pointer"
                    />
                    <UploadCloud size={32} className="text-zinc-500 mb-2" />
                    <p className="text-sm font-semibold text-zinc-300">
                      {uploadFile ? uploadFile.name : 'Click or Drag notes to upload'}
                    </p>
                  <span className="text-[11px] text-zinc-500 mt-1">Supports PDF, TXT, Markdown (Max 25MB)</span>
                  </div>

                  <button
                    type="submit"
                    disabled={!uploadFile || uploading}
                    className="bg-indigo-600 hover:bg-indigo-500 disabled:bg-indigo-800 text-white font-medium rounded-xl px-8 py-4 shadow-lg shadow-indigo-600/10 hover:shadow-indigo-600/20 transition-all flex items-center justify-center gap-2 cursor-pointer md:w-48 text-sm"
                  >
                    {uploading ? (
                      <>
                        <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"></div>
                        <span>Uploading...</span>
                      </>
                    ) : (
                      <>
                        <Sparkles size={16} />
                        <span>Add to Library</span>
                      </>
                    )}
                  </button>
                </form>
              </div>

              {/* Document Lists Grid */}
              <div className="space-y-4">
                <h3 className="text-sm font-bold uppercase tracking-wider text-zinc-400 flex items-center gap-2">
                  <span>Knowledge Base files</span>
                  {documents.some(d => ['queued', 'processing', 'retrying'].includes(d.status)) && (
                    <span className="flex items-center gap-1 text-[10px] text-indigo-400 font-semibold lowercase bg-indigo-500/10 px-2 py-0.5 rounded-full pulse-loader">
                      <RefreshCw size={10} className="animate-spin" />
                      Ingesting text vectors
                    </span>
                  )}
                </h3>
                
                {documents.length === 0 ? (
                  <div className="border border-zinc-900 rounded-2xl p-12 text-center text-zinc-500">
                    <FileText size={48} className="mx-auto mb-3 opacity-30" />
                    <p className="font-semibold text-sm">Your Document Library is empty.</p>
                    <p className="text-xs mt-1">Upload notes or textbook PDF files to start generating courses.</p>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {documents.map((doc) => (
                      <div key={doc.id} className="glass-panel p-5 rounded-2xl flex items-start gap-4 border border-zinc-900 hover:border-zinc-800 transition-all">
                        <div className={`p-3 rounded-xl border ${
                          doc.file_type === 'pdf' ? 'bg-red-500/10 border-red-500/20 text-red-400' : 'bg-indigo-500/10 border-indigo-500/20 text-indigo-400'
                        }`}>
                          <File size={22} />
                        </div>
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center justify-between gap-2">
                            <h4 className="font-bold text-sm text-white truncate" title={doc.filename}>{doc.filename}</h4>
                            <button
                              type="button"
                              onClick={() => handleDeleteDocument(doc.id, doc.filename)}
                              className="p-1.5 rounded-lg text-zinc-500 hover:text-red-400 hover:bg-red-500/10 transition-colors shrink-0"
                              title={`Delete ${doc.filename}`}
                              aria-label={`Delete ${doc.filename}`}
                            >
                              <Trash2 size={15} />
                            </button>
                          </div>
                          <div className="flex items-center gap-3 mt-2">
                            <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-md bg-zinc-900 border border-zinc-800 text-zinc-400">
                              {doc.file_type}
                            </span>
                            
                            {doc.status === 'completed' && (
                              <span className="flex items-center gap-1 text-[10px] font-semibold text-emerald-400">
                                <CheckCircle size={12} />
                                Indexed
                              </span>
                            )}
                    {['queued', 'processing', 'retrying'].includes(doc.status) && (
                              <span className="flex items-center gap-1 text-[10px] font-semibold text-indigo-400">
                                <RefreshCw size={12} className="animate-spin" />
                      {doc.status === 'queued' ? 'Queued...' : doc.status === 'retrying' ? 'Retrying...' : 'Vectorizing...'}
                              </span>
                            )}
                    {doc.status === 'failed' && (
                              <span className="flex items-center gap-1 text-[10px] font-semibold text-red-400">
                                <AlertCircle size={12} />
                        Ingestion Failed {doc.failure_reason ? `: ${doc.failure_reason}` : ''}
                              </span>
                            )}
                    {doc.status === 'failed' && <button type="button" onClick={() => documentApi.retry(doc.id).then(fetchLibrary).catch(e => alert(e.message))} className="mt-2 text-xs text-indigo-300 underline">Retry processing</button>}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
              
              {/* Quick Search */}
              <div className="glass-panel p-6 rounded-2xl border border-zinc-800 space-y-4">
                <h3 className="text-sm font-bold uppercase tracking-wider text-zinc-400">Semantic Vector Query</h3>
                <form onSubmit={handleSearch} className="flex gap-2">
                  <div className="relative flex-1">
                    <Search size={18} className="absolute left-4 top-3.5 text-zinc-500" />
                  <input
                      type="text"
                    aria-label="Search your uploaded documents"
                      value={searchQuery}
                      onChange={e => setSearchQuery(e.target.value)}
                      placeholder="Ask your document base a question directly (e.g. 'explain gradient descent')..."
                      className="w-full bg-zinc-900 border border-zinc-800 rounded-xl pl-12 pr-4 py-3 text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-all text-sm"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={searching || !searchQuery.trim()}
                    className="bg-zinc-800 hover:bg-zinc-700 disabled:bg-zinc-900 border border-zinc-700 hover:border-zinc-600 text-zinc-200 font-medium rounded-xl px-6 py-3 transition-all flex items-center gap-2 cursor-pointer text-sm"
                  >
                    {searching ? 'Querying...' : 'Search Vectors'}
                  </button>
                </form>
                
                {searchResults.length > 0 && (
                  <div className="space-y-3 pt-3 border-t border-zinc-900">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-zinc-500">Query top matches:</h4>
                    <div className="space-y-3">
                      {searchResults.map((chunk) => (
                        <div key={chunk.id} className="p-4 bg-zinc-900/50 border border-zinc-900 rounded-xl text-sm space-y-2">
                          <p className="text-zinc-300 leading-relaxed italic"><span aria-hidden="true">“</span>{chunk.text}<span aria-hidden="true">”</span></p>
                          <div className="flex items-center gap-2 text-xs font-semibold text-emerald-400">
                            <span className="bg-emerald-500/10 px-2 py-0.5 rounded border border-emerald-500/20">
                              Page {chunk.page_number}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

            </div>
          )}

          {/* TAB 2: COURSES LIST */}
          {activeTab === 'courses' && !selectedCourseId && (
            <div className="max-w-4xl mx-auto space-y-8 animate-slide-in">
              <div>
                <h1 className="text-3xl font-extrabold text-white tracking-tight">AI Generated Courses</h1>
                <p className="text-zinc-400 text-sm mt-1">Generate dynamic curriculums based on selected libraries.</p>
              </div>

              {/* Generate Course Outline */}
              <div className="glass-panel p-6 rounded-2xl border border-zinc-800 space-y-5">
                <h3 className="text-sm font-bold uppercase tracking-wider text-zinc-400 flex items-center gap-2">
                  <Sparkles size={16} className="text-indigo-400 animate-pulse" />
                  <span>Generate New Study Plan</span>
                </h3>
                
                <form onSubmit={handleGenerateCourse} className="space-y-5">
                  <div className="space-y-1">
                    <label htmlFor="course-topic" className="text-xs font-bold text-zinc-400 uppercase tracking-wider">Course Theme / Topic Prompt</label>
                    <input
                      type="text"
                      id="course-topic"
                      aria-label="Course topic"
                      value={coursePrompt}
                      onChange={e => setCoursePrompt(e.target.value)}
                      placeholder="e.g. 'Introductory Python Programming' or 'Deep Learning Optimizer Review'..."
                      className="w-full bg-zinc-900 border border-zinc-800 rounded-xl px-4 py-3.5 text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-all text-sm"
                      required
                    />
                  </div>

                  <div className="space-y-2">
                    <label className="text-xs font-bold text-zinc-400 uppercase tracking-wider block">Select reference materials:</label>
                    
                    {documents.filter(d => d.status === 'completed').length === 0 ? (
                      <span className="text-xs text-amber-400 bg-amber-500/10 border border-amber-500/20 px-3 py-2 rounded-xl block">
                        No completed documents available. Ingest a document in the library first.
                      </span>
                    ) : (
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        {documents.filter(d => d.status === 'completed').map(doc => {
                          const isSelected = selectedDocIds.includes(doc.id);
                          return (
                            <div
                              key={doc.id}
                              onClick={() => handleToggleDocSelect(doc.id)}
                              className={`p-3.5 border rounded-xl flex items-center gap-3 cursor-pointer select-none transition-all ${
                                isSelected 
                                  ? 'bg-indigo-600/10 border-indigo-500 text-white font-medium'
                                  : 'bg-zinc-900/30 border-zinc-900 hover:border-zinc-800 text-zinc-400'
                              }`}
                            >
                              <div className={`w-4 h-4 border rounded flex items-center justify-center ${
                                isSelected ? 'bg-indigo-500 border-indigo-500 text-white' : 'border-zinc-700'
                              }`}>
                                {isSelected && <span className="text-[10px]">✓</span>}
                              </div>
                              <span className="truncate text-xs">{doc.filename}</span>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  <button
                    type="submit"
                    disabled={generatingCourse || selectedDocIds.length === 0 || !coursePrompt.trim()}
                    className="w-full bg-indigo-600 hover:bg-indigo-500 disabled:bg-indigo-800 text-white font-medium rounded-xl py-3.5 shadow-lg shadow-indigo-600/10 hover:shadow-indigo-600/20 transition-all flex items-center justify-center gap-2 cursor-pointer text-sm"
                  >
                    {generatingCourse ? (
                      <>
                        <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"></div>
                        <span>Structuring curriculum blueprint (3-5s)...</span>
                      </>
                    ) : (
                      <>
                        <Sparkles size={16} />
                        <span>Generate Custom Study Outline</span>
                      </>
                    )}
                  </button>
                </form>
              </div>

              {/* Course Catalog list */}
              <div className="space-y-4">
                <h3 className="text-sm font-bold uppercase tracking-wider text-zinc-400">Available plans</h3>
                
                {courses.length === 0 ? (
                  <div className="border border-zinc-900 rounded-2xl p-12 text-center text-zinc-500">
                    <BookOpen size={48} className="mx-auto mb-3 opacity-30" />
                    <p className="font-semibold text-sm">No courses generated yet.</p>
                    <p className="text-xs mt-1">Configure the form above and submit to structure your learning outline.</p>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {courses.map((c) => (
                      <div 
                        key={c.id} 
                        onClick={() => handleSelectCourse(c.id)}
                        className="glass-panel p-6 rounded-2xl border border-zinc-900 hover:border-indigo-500/30 transition-all cursor-pointer space-y-4 group"
                      >
                        <div className="space-y-2">
                          <h4 className="font-extrabold text-lg text-white group-hover:text-indigo-400 transition-colors">{c.title}</h4>
                          <p className="text-zinc-400 text-xs line-clamp-2 leading-relaxed">{c.description}</p>
                        </div>
                        <div className="flex items-center justify-between text-xs font-semibold text-indigo-400 pt-2 border-t border-zinc-900">
                          <span>View Modules</span>
                          <ChevronRight size={14} className="group-hover:translate-x-1 transition-transform" />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 2: COURSE VIEW (STUDY ROOM) */}
          {activeTab === 'courses' && selectedCourseId && courseDetails && (
            <div className="h-full flex flex-col animate-slide-in">
              {/* Back to courses */}
              <div className="flex items-center justify-between mb-6 shrink-0">
                <button
                  onClick={() => setSelectedCourseId(null)}
                  className="flex items-center gap-1 text-xs font-semibold text-indigo-400 hover:text-indigo-300 transition-colors"
                >
                  ← Back to Plans list
                </button>
                <div className="flex items-center gap-2">
                  <span className="text-[10px] font-bold uppercase tracking-wider bg-indigo-500/10 border border-indigo-500/20 px-2 py-0.5 rounded text-indigo-400">
                    Active Study Course
                  </span>
                </div>
              </div>

              {/* Split layout: Course index (Left) & Reader (Right) */}
              <div className="flex-1 flex gap-6 overflow-hidden min-h-0">
                {/* Course outline module list (Left column) */}
                <div className="w-80 border border-zinc-900 rounded-2xl bg-zinc-950/20 overflow-y-auto p-4 shrink-0 space-y-5">
                  <div className="space-y-2 pb-3 border-b border-zinc-900">
                    <h3 className="font-extrabold text-base text-white">{courseDetails.title}</h3>
                    <p className="text-[11px] text-zinc-500 leading-relaxed">{courseDetails.description}</p>
                  </div>
                  
                  <div className="space-y-4">
                      {courseDetails.modules.map((mod, mIdx) => (
                      <div key={mIdx} className="space-y-2">
                        <h4 className="text-[11px] font-bold text-zinc-500 uppercase tracking-wider">{mod.module_title}</h4>
                        {mod.description && <p className="text-[10px] text-zinc-500">{mod.description}</p>}
                        <div className="space-y-1">
                          {mod.lessons.map((lesson) => {
                            const isSelected = selectedLessonId === lesson.id;
                            return (
                              <div
                                key={lesson.id}
                                onClick={() => handleSelectLesson(lesson.id)}
                                className={`w-full text-left px-3.5 py-3 rounded-xl cursor-pointer transition-all flex items-start justify-between select-none ${
                                  isSelected
                                    ? 'bg-indigo-600/10 border border-indigo-500/30 text-white font-medium'
                                    : 'border border-transparent hover:bg-zinc-900 text-zinc-400 hover:text-zinc-200'
                                }`}
                              >
                                <div className="space-y-1 pr-2 min-w-0">
                                  <p className="text-xs truncate font-bold">{lesson.lesson_title}</p>
                                  <p className="text-[10px] text-zinc-500 truncate leading-relaxed">{lesson.objective}</p>
                                </div>
                                {lesson.has_content && (
                                  <span className="text-emerald-400 shrink-0 mt-0.5" title="Content structured">
                                    <CheckCircle size={12} />
                                  </span>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Lesson Reader / Quiz viewport (Right column) */}
                <div className="flex-1 border border-zinc-900 rounded-2xl bg-zinc-900/10 flex flex-col overflow-hidden min-w-0 relative">
                  
                  {!selectedLessonId ? (
                    <div className="flex-1 flex flex-col items-center justify-center p-8 text-center text-zinc-500 space-y-4">
                      {recommendation && recommendation.type !== 'course_completed' && recommendation.lesson_id ? (
                        <div className="max-w-md p-6 bg-indigo-500/5 border border-indigo-500/10 rounded-2xl space-y-4 animate-pulse">
                          <Award className="w-8 h-8 text-indigo-400 mx-auto" />
                          <div>
                            <h4 className="text-sm font-bold text-white uppercase tracking-wider">Next Recommended Step</h4>
                            <p className="text-xs text-zinc-400 mt-2">{recommendation.message}</p>
                          </div>
                          <button
                            onClick={() => recommendation.lesson_id && handleSelectLesson(recommendation.lesson_id)}
                            className="bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold rounded-lg px-4 py-2 hover:scale-[1.02] active:scale-[0.98] transition-all cursor-pointer"
                          >
                            Study Recommended Lesson
                          </button>
                        </div>
                      ) : (
                        <div className="space-y-2">
                          <BookOpen size={48} className="mx-auto mb-2 opacity-30" />
                          <p className="font-semibold text-sm">Select a lesson on the left to begin studying.</p>
                          <p className="text-xs">Curriculum details are retrieved grounded in your original vector sources.</p>
                        </div>
                      )}
                    </div>
                  ) : lessonLoading ? (
                    <div className="flex-1 flex items-center justify-center">
                      <div className="text-center space-y-3">
                        <div className="w-10 h-10 border-4 border-indigo-500 border-t-transparent rounded-full animate-spin mx-auto"></div>
                        <p className="text-zinc-400 text-xs tracking-wider">Grounding references and writing lesson content (10-15s)...</p>
                      </div>
                    </div>
                  ) : activeQuiz ? (
                    // QUIZ VIEWPORT
                    <div className="flex-1 flex flex-col overflow-hidden">
                      <div className="p-5 border-b border-zinc-900 bg-zinc-950/20 flex items-center justify-between shrink-0">
                        <div>
                          <h3 className="font-extrabold text-sm text-white">Topic Assessment: {lessonDetails?.lesson_title}</h3>
                          <p className="text-[10px] text-zinc-500">Grading determines adaptive mastery score calculations.</p>
                        </div>
                        <button
                          onClick={() => { setActiveQuiz(null); setQuizResult(null); setQuizSubmitted(false); }}
                          className="text-xs font-semibold text-zinc-400 hover:text-zinc-200 transition-colors"
                        >
                          Cancel Quiz
                        </button>
                      </div>

                      <div className="flex-1 overflow-y-auto p-6 space-y-6">
                        {!quizSubmitted ? (
                          <form onSubmit={handleQuizSubmit} className="space-y-6">
                            {activeQuiz.map((q, qIdx) => (
                              <div key={q.id} className="space-y-3 p-5 bg-zinc-900/20 border border-zinc-900 rounded-xl">
                                <h4 className="text-sm font-bold text-white flex items-start gap-2.5">
                                  <span className="text-indigo-400 shrink-0">{qIdx + 1}.</span>
                                  <span>{q.question_text}</span>
                                </h4>
                                
                                {q.type === 'multiple_choice' ? (
                                  <div className="grid grid-cols-1 gap-2.5 mt-2.5 ml-6">
                                    {q.options?.map((opt, oIdx) => {
                                      const letter = String.fromCharCode(65 + oIdx); // A, B, C, D
                                      const isSelected = quizAnswers[q.id] === letter;
                                      return (
                                        <div
                                          key={oIdx}
                                          onClick={() => setQuizAnswers(prev => ({ ...prev, [q.id]: letter }))}
                                          className={`p-3 border rounded-xl text-xs cursor-pointer select-none transition-all flex items-center gap-3 ${
                                            isSelected 
                                              ? 'bg-indigo-600/10 border-indigo-500 text-white font-medium'
                                              : 'bg-zinc-900/10 border-zinc-900 hover:border-zinc-800 text-zinc-400'
                                          }`}
                                        >
                                          <div className={`w-5 h-5 rounded-full border flex items-center justify-center text-[10px] font-bold ${
                                            isSelected ? 'bg-indigo-500 border-indigo-500 text-white' : 'border-zinc-700 text-zinc-500'
                                          }`}>
                                            {letter}
                                          </div>
                                          <span>{opt}</span>
                                        </div>
                                      );
                                    })}
                                  </div>
                                ) : (
                                  <div className="mt-2.5 ml-6">
                                    <input
                                      type="text"
                                      value={quizAnswers[q.id] || ''}
                                      onChange={e => setQuizAnswers(prev => ({ ...prev, [q.id]: e.target.value }))}
                                      placeholder="Write your explanation answer..."
                                      className="w-full bg-zinc-900 border border-zinc-800 rounded-xl px-4 py-3 text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500 text-xs"
                                      required
                                    />
                                  </div>
                                )}
                              </div>
                            ))}

                            <button
                              type="submit"
                              disabled={submittingQuiz}
                              className="w-full bg-indigo-600 hover:bg-indigo-500 disabled:bg-indigo-800 text-white font-medium rounded-xl py-3.5 shadow-lg shadow-indigo-600/10 hover:shadow-indigo-600/20 transition-all flex items-center justify-center gap-2 cursor-pointer text-sm"
                            >
                              {submittingQuiz ? 'Grading quiz attempt...' : 'Submit Answers'}
                            </button>
                          </form>
                        ) : quizResult ? (
                          // QUIZ RESULTS REPORT
                          <div className="space-y-6 animate-slide-in">
                            <div className="p-6 bg-zinc-900/30 border border-zinc-900 rounded-2xl flex flex-col md:flex-row items-center justify-between gap-6">
                              <div className="space-y-1.5 text-center md:text-left">
                                <h4 className="font-extrabold text-lg text-white">Assessment Submitted</h4>
                                <p className="text-zinc-500 text-xs">Calculated score determines topic mastery gains.</p>
                              </div>
                              <div className="flex items-center gap-6 shrink-0">
                                <div className="text-center">
                                  <p className="text-[10px] font-semibold text-zinc-500 uppercase tracking-wider">Score</p>
                                  <p className="text-3xl font-extrabold text-white mt-1">{(quizResult.score * 100).toFixed(0)}%</p>
                                </div>
                                <div className="text-center">
                                  <p className="text-[10px] font-semibold text-zinc-500 uppercase tracking-wider">New Mastery</p>
                                  <p className="text-3xl font-extrabold text-emerald-400 mt-1">{(quizResult.updated_mastery * 100).toFixed(0)}%</p>
                                </div>
                              </div>
                            </div>

                            <div className="space-y-4">
                              <h4 className="text-xs font-bold uppercase tracking-wider text-zinc-500">Grading verification:</h4>
                              {quizResult.questions_graded.map((grad, idx) => (
                                <div key={grad.question_id} className={`p-5 border rounded-2xl space-y-3 ${
                                  grad.is_correct 
                                    ? 'bg-emerald-500/5 border-emerald-500/15'
                                    : 'bg-red-500/5 border-red-500/15'
                                }`}>
                                  <h5 className="text-sm font-bold text-white flex items-start gap-2.5">
                                    <span className="text-zinc-500 shrink-0">{idx + 1}.</span>
                                    <span>{grad.question_text}</span>
                                    <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full select-none ml-auto shrink-0 ${
                                      grad.is_correct 
                                        ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                                        : 'bg-red-500/10 text-red-400 border border-red-500/20'
                                    }`}>
                                      {grad.is_correct ? 'Correct' : 'Incorrect'}
                                    </span>
                                  </h5>
                                  <div className="text-xs ml-6 space-y-1.5 text-zinc-400 leading-relaxed">
                                    <p><strong className="text-zinc-300">Your answer:</strong> <span>“{grad.student_answer || 'N/A'}”</span></p>
                                    <p><strong className="text-zinc-300">Correct answer:</strong> <span>“{grad.correct_answer}”</span></p>
                                    <p className="text-zinc-500 italic mt-2 border-l-2 border-zinc-700 pl-3"><span>“{grad.explanation}”</span></p>
                                  </div>
                                </div>
                              ))}
                            </div>

                            <button
                              onClick={() => { setActiveQuiz(null); setQuizResult(null); setQuizSubmitted(false); }}
                              className="w-full bg-zinc-800 hover:bg-zinc-700 text-zinc-200 border border-zinc-700 font-semibold rounded-xl py-3 cursor-pointer text-sm"
                            >
                              Exit Quiz
                            </button>
                          </div>
                        ) : null}
                      </div>
                    </div>
                  ) : (
                    // LESSON VIEWER
                    <div className="flex-1 flex flex-col overflow-hidden">
                      <div className="p-5 border-b border-zinc-900 bg-zinc-950/20 flex items-center justify-between shrink-0">
                        <div>
                          <h3 className="font-extrabold text-sm text-white">{lessonDetails?.lesson_title}</h3>
                          <p className="text-[10px] text-zinc-500">Objective: {lessonDetails?.objective}</p>
                        </div>
                        <div className="flex items-center gap-3">
                          <button
                            onClick={() => {
                              if (!lessonDetails) return;
                              setActiveQuiz(lessonDetails.quiz_questions);
                              setQuizAnswers({});
                              setQuizResult(null);
                              setQuizSubmitted(false);
                            }}
                            className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium rounded-xl px-4 py-2.5 shadow-lg shadow-indigo-600/10 hover:shadow-indigo-600/20 transition-all flex items-center gap-2 cursor-pointer text-xs"
                          >
                            <Play size={12} fill="currentColor" />
                            <span>Take Quiz</span>
                          </button>
                          
                          <button
                            onClick={() => setTutorOpen(!tutorOpen)}
                            className={`p-2.5 rounded-xl border transition-all ${
                              tutorOpen 
                                ? 'bg-indigo-600 border-indigo-500 text-white' 
                                : 'bg-zinc-800 border-zinc-700 text-zinc-400 hover:bg-zinc-700 hover:text-zinc-200'
                            }`}
                          >
                            <MessageSquare size={16} />
                          </button>
                        </div>
                      </div>

                      {/* Lesson markdown panel */}
                      <div className="flex-1 overflow-y-auto p-6 md:p-8 space-y-4">
                        <div className="prose prose-invert max-w-none">
                          {renderMarkdown(lessonDetails?.content ?? '')}
                        </div>
                        
                        {lessonDetails?.practice_questions && (
                          <div className="mt-8 p-6 bg-indigo-500/5 border border-indigo-500/10 rounded-2xl space-y-3">
                            <h4 className="text-sm font-bold text-white flex items-center gap-2">
                              <Sparkles size={16} className="text-indigo-400" />
                              <span>Study Practice Activity</span>
                            </h4>
                            <p className="text-xs text-zinc-300 leading-relaxed whitespace-pre-wrap">{lessonDetails.practice_questions}</p>
                          </div>
                        )}
                      </div>
                    </div>
                  )}

                  {/* AI TUTOR SLIDING DRAWER */}
                  {tutorOpen && selectedCourseId && (
                    <div className="absolute right-0 top-0 bottom-0 w-80 bg-zinc-950/95 border-l border-zinc-900 shadow-2xl flex flex-col overflow-hidden animate-slide-in z-20">
                      <div className="p-4 border-b border-zinc-900 bg-zinc-900/20 flex items-center justify-between shrink-0">
                        <h4 className="text-xs font-bold uppercase tracking-wider text-zinc-300">Grounded AI Tutor</h4>
                        <button
                          onClick={() => setTutorOpen(false)}
                          className="text-[10px] font-semibold text-zinc-500 hover:text-zinc-200 transition-colors"
                        >
                          Hide Chat
                        </button>
                      </div>

                      <div className="flex-1 overflow-y-auto p-4 space-y-4 scrollbar-thin">
                        {tutorMessages.map((msg, mIdx) => {
                          const isUser = msg.role === 'user';
                          return (
                            <div key={mIdx} className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
                              <div className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-xs leading-relaxed ${
                                isUser 
                                  ? 'bg-indigo-600 text-white font-medium rounded-tr-none'
                                  : 'bg-zinc-900 border border-zinc-800 text-zinc-300 rounded-tl-none'
                              }`}>
                                {msg.content}
                              </div>
                              {!isUser && msg.citations && msg.citations.length > 0 && (
                                <div className="flex flex-wrap gap-1 mt-1 max-w-[85%]">
                                  {msg.citations.map(citation => (
                                    <span key={citation.chunk_id} className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/20" title={`Retrieved source chunk ${citation.chunk_id}`}>
                                      Verified: {citation.document_name}, Page {citation.page_number ?? 'unknown'}
                                    </span>
                                  ))}
                                </div>
                              )}
                            </div>
                          );
                        })}
                        {tutorLoading && (
                          <div className="flex justify-start">
                            <div className="bg-zinc-900 border border-zinc-800 rounded-2xl rounded-tl-none px-4 py-3 text-xs text-zinc-500 flex items-center gap-2">
                              <div className="flex gap-1">
                                <span className="w-1.5 h-1.5 bg-zinc-500 rounded-full animate-bounce" style={{ animationDelay: '0ms' }}></span>
                                <span className="w-1.5 h-1.5 bg-zinc-500 rounded-full animate-bounce" style={{ animationDelay: '150ms' }}></span>
                                <span className="w-1.5 h-1.5 bg-zinc-500 rounded-full animate-bounce" style={{ animationDelay: '300ms' }}></span>
                              </div>
                              <span>Tutor reading source page vectors...</span>
                            </div>
                          </div>
                        )}
                        <div ref={chatEndRef} />
                      </div>

                      <form onSubmit={handleSendTutor} className="p-3 border-t border-zinc-900 shrink-0 bg-zinc-950 flex gap-2">
                        <input
                          type="text"
                          value={tutorInput}
                          onChange={e => setTutorInput(e.target.value)}
                          placeholder="Ask about pages..."
                          className="flex-1 bg-zinc-900 border border-zinc-850 rounded-xl px-3.5 py-2.5 text-xs text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500"
                          disabled={tutorLoading}
                        />
                        <button
                          type="submit"
                          disabled={tutorLoading || !tutorInput.trim()}
                          className="p-2.5 bg-indigo-600 hover:bg-indigo-500 disabled:bg-indigo-800 text-white rounded-xl cursor-pointer"
                        >
                          <Send size={14} />
                        </button>
                      </form>
                    </div>
                  )}

                </div>
              </div>
            </div>
          )}

          {/* TAB 3: PROGRESS HUB */}
          {activeTab === 'progress' && (
            <div className="max-w-4xl mx-auto space-y-8 animate-slide-in">
              <div>
                <h1 className="text-3xl font-extrabold text-white tracking-tight">Progress & Adaptation Hub</h1>
                <p className="text-zinc-400 text-sm mt-1">Check topic mastery reports and adaptive curriculum suggestions.</p>
              </div>

              {/* Progress Summary Cards */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                <div className="glass-panel p-6 rounded-2xl border border-zinc-900 flex items-center gap-5">
                  <div className="w-12 h-12 bg-indigo-500/10 text-indigo-400 rounded-xl flex items-center justify-center border border-indigo-500/20 shadow-inner shrink-0">
                    <Award size={24} />
                  </div>
                  <div>
                    <h3 className="text-xs font-semibold text-zinc-500 uppercase tracking-wider">Average Topic Mastery</h3>
                    <p className="text-2xl font-extrabold text-white mt-1">
                      {progressReport.masteries.length > 0 
                        ? `${(progressReport.masteries.reduce((a, b) => a + b.score, 0) / progressReport.masteries.length * 100).toFixed(0)}%`
                        : '0%'
                      }
                    </p>
                  </div>
                </div>

                <div className="glass-panel p-6 rounded-2xl border border-zinc-900 flex items-center gap-5">
                  <div className="w-12 h-12 bg-indigo-500/10 text-indigo-400 rounded-xl flex items-center justify-center border border-indigo-500/20 shadow-inner shrink-0">
                    <TrendingUp size={24} />
                  </div>
                  <div>
                    <h3 className="text-xs font-semibold text-zinc-500 uppercase tracking-wider">Assessment Attempts</h3>
                    <p className="text-2xl font-extrabold text-white mt-1">{progressReport.recent_attempts.length} quizzes</p>
                  </div>
                </div>
              </div>

              {/* Topic Mastery List */}
              <div className="glass-panel p-6 rounded-2xl border border-zinc-850 space-y-5">
                <h3 className="text-sm font-bold uppercase tracking-wider text-zinc-400">Mastery Report per Concept</h3>
                
                {progressReport.masteries.length === 0 ? (
                  <p className="text-xs text-zinc-500 text-center py-6">No topics attempted yet. Complete a quiz to check mastery scores.</p>
                ) : (
                  <div className="space-y-4">
                    {progressReport.masteries.map((m, idx) => {
                      const percentage = m.score * 100;
                      // Mastery color coding
                      let colorClass = 'bg-red-500';
                      let textClass = 'text-red-400';
                      if (m.score >= 0.8) {
                        colorClass = 'bg-emerald-500';
                        textClass = 'text-emerald-400';
                      } else if (m.score >= 0.5) {
                        colorClass = 'bg-amber-500';
                        textClass = 'text-amber-400';
                      }
                      
                      return (
                        <div key={idx} className="space-y-1.5">
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-semibold text-white">{m.topic}</span>
                            <span className={`font-bold ${textClass}`}>{percentage.toFixed(0)}%</span>
                          </div>
                          <div className="w-full bg-zinc-900 rounded-full h-2 border border-zinc-800">
                            <div className={`h-1.5 rounded-full ${colorClass}`} style={{ width: `${percentage}%` }}></div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Recent attempts list */}
              <div className="glass-panel p-6 rounded-2xl border border-zinc-850 space-y-5">
                <h3 className="text-sm font-bold uppercase tracking-wider text-zinc-400">Recent Quiz Submissions</h3>
                
                {progressReport.recent_attempts.length === 0 ? (
                  <p className="text-xs text-zinc-500 text-center py-6">No quiz attempts recorded yet.</p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left border-collapse">
                      <thead>
                        <tr className="border-b border-zinc-900 text-[10px] font-bold text-zinc-500 uppercase tracking-wider">
                          <th className="py-3 px-4">Lesson Topic</th>
                          <th className="py-3 px-4">Score</th>
                          <th className="py-3 px-4">Attempt Date</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-zinc-900 text-xs">
                        {progressReport.recent_attempts.map((att) => (
                          <tr key={att.id} className="text-zinc-300">
                            <td className="py-3 px-4 font-semibold text-white">{att.lesson_title}</td>
                            <td className="py-3 px-4">
                              <span className={`font-bold ${att.score >= 0.8 ? 'text-emerald-400' : att.score >= 0.5 ? 'text-amber-400' : 'text-red-400'}`}>
                                {(att.score * 100).toFixed(0)}%
                              </span>
                            </td>
                            <td className="py-3 px-4 text-zinc-500">{new Date(att.created_at).toLocaleDateString()}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}

        </div>
      </main>
    </div>
  );
}
