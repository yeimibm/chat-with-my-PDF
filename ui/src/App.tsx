import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, FormEvent } from 'react'

type Step = {
  key: string
  label: string
  status: 'pending' | 'active' | 'done' | 'error'
}

type DocumentItem = {
  id: string
  title: string
  original_filename: string
  status: 'uploaded' | 'processing' | 'processed' | 'error'
  created_at: string
  updated_at: string
  collection_name: string
  file_path: string
  file_size: number
  page_count: number | null
  chunk_count: number | null
  error_message: string | null
  last_answer: string | null
  last_question: string | null
  summary: string | null
  summary_pages: number[]
  suggested_questions: string[]
  steps: Step[]
}

type Fragment = {
  id: string
  score: number
  score_percent: number
  snippet: string
  reference: {
    index: number
    source: string
    page: number | null
    page_label: string
  }
}

type AskResponse = {
  answer: string
  cautious: boolean
  question: string
  fragments: Fragment[]
  pages: number[]
  document: DocumentItem
}

type ChatEntry = {
  id: string
  role: 'user' | 'assistant'
  content: string
  cautious?: boolean
  pages?: number[]
}

const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

const featuredGradients = [
  'card card-purple',
  'card card-gold',
  'card card-sky',
]

function renderRichText(content: string) {
  return content.split(/\n\s*\n/).map((paragraph, index) => {
    const parts = paragraph.split(/(\*\*.*?\*\*)/g)
    return (
      <p key={`${paragraph}-${index}`}>
        {parts.map((part, partIndex) => {
          if (part.startsWith('**') && part.endsWith('**')) {
            return <strong key={`${part}-${partIndex}`}>{part.slice(2, -2)}</strong>
          }
          return <span key={`${part}-${partIndex}`}>{part}</span>
        })}
      </p>
    )
  })
}

function formatStatus(status: DocumentItem['status']) {
  switch (status) {
    case 'uploaded':
      return 'Listo para procesar'
    case 'processing':
      return 'Procesando...'
    case 'processed':
      return 'Procesado'
    case 'error':
      return 'Con error'
    default:
      return status
  }
}

function App() {
  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [selectedDocumentId, setSelectedDocumentId] = useState<string | null>(null)
  const [question, setQuestion] = useState('')
  const [chat, setChat] = useState<ChatEntry[]>([])
  const [fragments, setFragments] = useState<Fragment[]>([])
  const [isLoadingDocuments, setIsLoadingDocuments] = useState(true)
  const [isUploading, setIsUploading] = useState(false)
  const [isProcessing, setIsProcessing] = useState(false)
  const [isAsking, setIsAsking] = useState(false)
  const [areMiniFragmentsVisible, setAreMiniFragmentsVisible] = useState(true)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const chatScrollRef = useRef<HTMLDivElement | null>(null)
  const processingDocumentIdRef = useRef<string | null>(null)

  const selectedDocument =
    documents.find((document) => document.id === selectedDocumentId) ?? null

  useEffect(() => {
    void fetchDocuments()
  }, [])

  useEffect(() => {
    if (!selectedDocument && documents.length > 0) {
      setSelectedDocumentId(documents[0].id)
    }
  }, [documents, selectedDocument])

  useEffect(() => {
    if (!selectedDocument) return
    if (selectedDocument.status === 'uploaded') {
      void processDocument(selectedDocument.id)
    }
  }, [selectedDocument?.id, selectedDocument?.status])

  useEffect(() => {
    if (selectedDocument?.status !== 'processing') return

    const intervalId = window.setInterval(() => {
      void refreshSelectedDocument(selectedDocument.id)
    }, 2500)

    return () => window.clearInterval(intervalId)
  }, [selectedDocument?.id, selectedDocument?.status])

  useEffect(() => {
    if (!chatScrollRef.current) return
    chatScrollRef.current.scrollTo({
      top: chatScrollRef.current.scrollHeight,
      behavior: 'smooth',
    })
  }, [chat, fragments, selectedDocument?.summary])

  async function fetchDocuments() {
    setIsLoadingDocuments(true)
    try {
      const response = await fetch(`${API_URL}/documents`)
      const payload = await response.json()
      setDocuments(payload.documents ?? [])
      if (!selectedDocumentId && payload.documents?.length) {
        setSelectedDocumentId(payload.documents[0].id)
      }
    } catch {
      setErrorMessage('No fue posible cargar la lista de documentos.')
    } finally {
      setIsLoadingDocuments(false)
    }
  }

  async function refreshSelectedDocument(documentId: string) {
    const response = await fetch(`${API_URL}/documents/${documentId}`)
    const payload = await response.json()
    const updated = payload.document as DocumentItem
    setDocuments((current) =>
      current.map((item) => (item.id === updated.id ? updated : item)),
    )
  }

  async function processDocument(documentId: string) {
    if (processingDocumentIdRef.current === documentId) return

    processingDocumentIdRef.current = documentId
    setIsProcessing(true)
    setErrorMessage(null)
    try {
      const response = await fetch(`${API_URL}/documents/${documentId}/process`, {
        method: 'POST',
      })

      const payload = await response.json()
      if (!response.ok) {
        throw new Error(payload.detail ?? 'No fue posible procesar el documento.')
      }

      const processed = payload.document as DocumentItem
      setDocuments((current) =>
        current.map((item) => (item.id === processed.id ? processed : item)),
      )
      setSelectedDocumentId(processed.id)
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : 'Error durante el procesamiento.',
      )
      await refreshSelectedDocument(documentId)
    } finally {
      processingDocumentIdRef.current = null
      setIsProcessing(false)
    }
  }

  async function handleUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    if (!file) return

    setIsUploading(true)
    setErrorMessage(null)

    try {
      const formData = new FormData()
      formData.append('file', file)

      const response = await fetch(`${API_URL}/documents/upload`, {
        method: 'POST',
        body: formData,
      })

      const payload = await response.json()
      if (!response.ok) {
        throw new Error(payload.detail ?? 'No fue posible subir el PDF.')
      }

      const uploaded = payload.document as DocumentItem
      setDocuments((current) => [uploaded, ...current])
      setSelectedDocumentId(uploaded.id)
      setChat([])
      setFragments([])
      await processDocument(uploaded.id)
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Error al subir el PDF.')
    } finally {
      setIsUploading(false)
      if (fileInputRef.current) {
        fileInputRef.current.value = ''
      }
    }
  }

  async function handleAsk(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    await submitQuestion(question)
  }

  async function submitQuestion(rawQuestion: string) {
    if (!selectedDocument || !rawQuestion.trim()) return

    const currentQuestion = rawQuestion.trim()
    setQuestion('')
    setIsAsking(true)
    setErrorMessage(null)
    setChat((current) => [
      ...current,
      { id: crypto.randomUUID(), role: 'user', content: currentQuestion },
    ])

    try {
      const response = await fetch(`${API_URL}/documents/${selectedDocument.id}/ask`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ question: currentQuestion }),
      })

      const payload = (await response.json()) as AskResponse | { detail?: string }
      if (!response.ok || !('answer' in payload)) {
        const detail = 'detail' in payload ? payload.detail : undefined
        throw new Error(detail ?? 'No fue posible obtener una respuesta.')
      }

      setChat((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: payload.answer,
          cautious: payload.cautious,
          pages: payload.pages,
        },
      ])
      setFragments(payload.fragments)
      setDocuments((current) =>
        current.map((item) => (item.id === payload.document.id ? payload.document : item)),
      )
    } catch (error) {
      setChat((current) => current.slice(0, -1))
      setQuestion(currentQuestion)
      setErrorMessage(
        error instanceof Error ? error.message : 'No fue posible responder la pregunta.',
      )
    } finally {
      setIsAsking(false)
    }
  }

  return (
    <div className="app-shell">
      <div className="ambient ambient-left" />
      <div className="ambient ambient-right" />

      <header className="topbar">
        <div className="pill-group">
          <button className="tab active">Todos</button>
          <button className="tab">Cuadernos destacados</button>
        </div>
        <div className="toolbar">
          <div className="icon-pill">⌕</div>
          <div className="toggle-pill">
            <span className="toggle active">✓</span>
            <span className="toggle">◫</span>
            <span className="toggle">☰</span>
          </div>
          <button className="sort-pill">Mas recientes ▾</button>
          <button className="create-button">+ Crear nuevo</button>
        </div>
      </header>

      <main className="dashboard">
        <section className="featured-panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Biblioteca inteligente</p>
              <h1>Cuadernos destacados</h1>
            </div>
            <button className="ghost-button">Ver todo →</button>
          </div>

          <div className="featured-grid">
            {documents.slice(0, 3).map((document, index) => (
              <button
                key={document.id}
                className={featuredGradients[index % featuredGradients.length]}
                onClick={() => setSelectedDocumentId(document.id)}
              >
                <div className="card-topline">
                  <span className="badge">{document.status === 'processed' ? 'RAG listo' : 'PDF'}</span>
                  <span className="badge ghost">{document.page_count ?? '...'} paginas</span>
                </div>
                <div className="card-content">
                  <p>{document.title}</p>
                  <span>
                    {new Date(document.updated_at).toLocaleDateString()} ·{' '}
                    {document.chunk_count ?? 0} fragmentos
                  </span>
                </div>
              </button>
            ))}
            {documents.length === 0 && (
              <div className="empty-featured">
                Sube tu primer PDF para crear un cuaderno interactivo.
              </div>
            )}
          </div>
        </section>

        <section className="workspace">
          <aside className="sidebar glass-panel">
            <div className="sidebar-header">
              <div>
                <p className="eyebrow">Mis documentos</p>
                <h2>Panel RAG</h2>
              </div>
              <button className="mini-icon">⌁</button>
            </div>

            <label className="upload-button">
              {isUploading ? 'Subiendo...' : '+ Subir PDF'}
              <input
                ref={fileInputRef}
                type="file"
                accept="application/pdf"
                onChange={handleUpload}
                hidden
              />
            </label>

            <div className="document-list">
              {isLoadingDocuments && <p className="muted">Cargando documentos...</p>}
              {!isLoadingDocuments && documents.length === 0 && (
                <p className="muted">
                  Aun no hay PDFs. Sube uno y luego procesa su contenido.
                </p>
              )}
              {documents.map((document) => (
                <button
                  key={document.id}
                  className={`document-item ${
                    document.id === selectedDocumentId ? 'selected' : ''
                  } ${document.status}`}
                  onClick={() => {
                    setSelectedDocumentId(document.id)
                    setFragments([])
                    setChat([])
                    setAreMiniFragmentsVisible(true)
                  }}
                >
                  <div className="document-icon">📄</div>
                  <div className="document-meta">
                    <strong>{document.original_filename}</strong>
                    <span>{formatStatus(document.status)}</span>
                  </div>
                </button>
              ))}
            </div>

            <div className="processing-box">
              <div className="processing-header">
                <h3>Estado del procesamiento</h3>
                <span className={`status-chip ${selectedDocument?.status ?? 'idle'}`}>
                  {isProcessing || selectedDocument?.status === 'processing'
                    ? 'Automatico'
                    : selectedDocument?.status === 'processed'
                      ? 'Listo'
                      : selectedDocument
                        ? 'En espera'
                        : 'Sin documento'}
                </span>
              </div>

              <p className="processing-note">
                El analisis arranca automaticamente al subir tu PDF. Solo espera a que
                todos los pasos queden en verde.
              </p>

              {selectedDocument ? (
                <ol className="steps-list">
                  {selectedDocument.steps.map((step) => (
                    <li key={step.key}>
                      <span>{step.label}</span>
                      <span className={`step-state ${step.status}`}>
                        {step.status === 'done' && '✓'}
                        {step.status === 'active' && '...'}
                        {step.status === 'error' && '!'}
                        {step.status === 'pending' && '○'}
                      </span>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="muted">Selecciona un documento para ver sus pasos.</p>
              )}

              {selectedDocument?.error_message && (
                <p className="error-inline">{selectedDocument.error_message}</p>
              )}
            </div>
          </aside>

          <section className="chat-panel glass-panel">
            <div className="chat-header">
              <div>
                <p className="eyebrow">Chat con tu PDF</p>
                <h2>{selectedDocument?.title ?? 'Selecciona un documento'}</h2>
              </div>
              <div className="chat-tools">
                <span className="avatar">A</span>
                <span className="avatar active">A</span>
                <span className="avatar">•</span>
              </div>
            </div>

            {errorMessage && <div className="banner-error">{errorMessage}</div>}

            <div className="chat-body">
              <div className="chat-content" ref={chatScrollRef}>
              {selectedDocument?.summary && chat.length === 0 && (
                <article className="message-bubble assistant summary-card">
                  <h3>Resumen inicial</h3>
                  <div className="summary-text">{renderRichText(selectedDocument.summary)}</div>
                  {selectedDocument.summary_pages.length > 0 && (
                    <div className="page-pills">
                      {selectedDocument.summary_pages.map((page) => (
                        <span key={page} className="page-pill">
                          p.{page}
                        </span>
                      ))}
                    </div>
                  )}
                </article>
              )}

              {selectedDocument && selectedDocument.suggested_questions.length > 0 && (
                <section className="suggestions-box">
                  <h3>Preguntas sugeridas</h3>
                  <div className="suggestions-list">
                    {selectedDocument.suggested_questions.map((suggestion) => (
                      <button
                        key={suggestion}
                        className="suggestion-chip"
                        disabled={isAsking || selectedDocument.status !== 'processed'}
                        onClick={() => void submitQuestion(suggestion)}
                      >
                        {suggestion}
                      </button>
                    ))}
                  </div>
                </section>
              )}

              {chat.length === 0 && (
                <div className="empty-chat">
                  <p>Haz preguntas sobre tu PDF y la respuesta usara solo el contexto recuperado.</p>
                </div>
              )}

              {chat.map((entry) => (
                <article
                  key={entry.id}
                  className={`message-bubble ${entry.role} ${entry.cautious ? 'cautious' : ''}`}
                >
                  <h3>{entry.role === 'user' ? 'Pregunta' : 'Respuesta'}</h3>
                  <div className="message-text">{renderRichText(entry.content)}</div>
                  {entry.pages && entry.pages.length > 0 && (
                    <div className="page-pills">
                      {entry.pages.map((page) => (
                        <span key={page} className="page-pill">
                          p.{page}
                        </span>
                      ))}
                    </div>
                  )}
                </article>
              ))}
              </div>

              <div className="fragment-strip">
                <div className="fragment-strip-header">
                  <h3>Fragmentos recuperados</h3>
                  <button
                    type="button"
                    className="toggle-fragments-button"
                    onClick={() => setAreMiniFragmentsVisible((current) => !current)}
                  >
                    {areMiniFragmentsVisible ? 'Ocultar' : 'Mostrar'}
                  </button>
                </div>
                {areMiniFragmentsVisible && (
                  <div className="mini-fragments">
                    {fragments.slice(0, 3).map((fragment) => (
                      <div key={fragment.id} className="mini-fragment">
                        <div className="mini-fragment-header">
                          <span>#{fragment.reference.index}</span>
                          <span>{fragment.reference.page_label}</span>
                        </div>
                        <p>{fragment.snippet.slice(0, 120)}...</p>
                      </div>
                    ))}
                    {fragments.length === 0 && (
                      <p className="muted">Aqui apareceran los chunks que ayudaron a responder.</p>
                    )}
                  </div>
                )}
              </div>
            </div>

            <form className="question-form" onSubmit={handleAsk}>
              <textarea
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                placeholder={
                  selectedDocument?.status === 'processed'
                    ? 'Escribe tu pregunta aqui...'
                    : 'Sube un PDF y espera a que termine el procesamiento automatico...'
                }
                disabled={!selectedDocument || selectedDocument.status !== 'processed' || isAsking}
              />
              <button
                type="submit"
                disabled={!selectedDocument || selectedDocument.status !== 'processed' || isAsking}
              >
                {isAsking ? 'Consultando...' : 'Enviar'}
              </button>
            </form>
          </section>

          <aside className="evidence-panel glass-panel">
            <div className="evidence-header">
              <p className="eyebrow">Soporte documental</p>
              <h2>Fragmentos que ayudaron a responder</h2>
            </div>

            <div className="evidence-list">
              {fragments.map((fragment) => (
                <article key={fragment.id} className="evidence-card">
                  <div className="evidence-rank">
                    <strong>{fragment.reference.index}</strong>
                    <span>{fragment.score_percent}%</span>
                  </div>
                  <div className="evidence-body">
                    <div className="evidence-meta">
                      <span>{fragment.reference.source}</span>
                      <span>{fragment.reference.page_label}</span>
                    </div>
                    <p>{fragment.snippet}</p>
                  </div>
                </article>
              ))}
              {fragments.length === 0 && (
                <div className="empty-evidence">
                  Los fragmentos relevantes apareceran aqui despues de cada consulta.
                </div>
              )}
            </div>
          </aside>
        </section>
      </main>
    </div>
  )
}

export default App
