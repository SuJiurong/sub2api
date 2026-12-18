package service

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"math/rand/v2"
	"net/http"
	"net/http/httptrace"
	"sync"
	"time"

	"github.com/Wei-Shaw/sub2api/internal/pkg/ctxkey"
	"github.com/Wei-Shaw/sub2api/internal/pkg/logger"
	"github.com/gin-gonic/gin"
	"github.com/google/uuid"
	"github.com/tidwall/gjson"
	"go.uber.org/zap"
)

const responsesTimingKey = "responses.http.sample.v1"

type responsesSample struct {
	origin          time.Time
	id, requestHash string
	attempt         int
}

func SampleResponsesHTTP(c *gin.Context, origin time.Time, percent int) {
	if percent <= 0 || (percent < 100 && rand.IntN(100) >= percent) {
		return
	}
	requestID, _ := c.Request.Context().Value(ctxkey.RequestID).(string)
	sample := &responsesSample{origin: origin, id: uuid.NewString()}
	if requestID != "" {
		digest := sha256.Sum256([]byte(requestID))
		sample.requestHash = hex.EncodeToString(digest[:])
	}
	c.Set(responsesTimingKey, sample)
}

type responsesAttempt struct {
	mu                                      sync.Mutex
	sample                                  *responsesSample
	number, status, connections             int
	wire                                    int
	acquiring                               bool
	route                                   string
	pass, closed, terminalOK, terminalError bool
	start                                   int64
	got, wrote, headers, text               *int64
	reused, idle                            *bool
}

func beginResponsesAttempt(c *gin.Context, req *http.Request, proxy string, pass bool) (*http.Request, *responsesAttempt) {
	if c == nil {
		return req, nil
	}
	value, _ := c.Get(responsesTimingKey)
	sample, _ := value.(*responsesSample)
	if sample == nil {
		return req, nil
	}
	sample.attempt++
	attempt := &responsesAttempt{sample: sample, number: sample.attempt, wire: 1, start: time.Since(sample.origin).Microseconds(), route: "direct", pass: pass}
	if proxy != "" {
		attempt.route = "proxy"
	}
	trace := &httptrace.ClientTrace{
		GetConn: func(_ string) {
			attempt.mu.Lock()
			defer attempt.mu.Unlock()
			if attempt.closed {
				return
			}
			if attempt.acquiring {
				attempt.logLocked("transport_replay")
				attempt.wire++
				attempt.start = *attempt.now()
				attempt.got, attempt.wrote = nil, nil
				attempt.reused, attempt.idle = nil, nil
				attempt.connections = 0
			}
			attempt.acquiring = true
		},
		GotConn: func(info httptrace.GotConnInfo) {
			attempt.mu.Lock()
			defer attempt.mu.Unlock()
			attempt.connections++
			if attempt.connections == 1 {
				attempt.got = attempt.now()
				reused, idle := info.Reused, info.WasIdle
				attempt.reused, attempt.idle = &reused, &idle
			}
		},
		WroteRequest: func(info httptrace.WroteRequestInfo) {
			attempt.mu.Lock()
			defer attempt.mu.Unlock()
			if info.Err == nil && attempt.wrote == nil {
				attempt.wrote = attempt.now()
			}
		},
	}
	return req.WithContext(httptrace.WithClientTrace(req.Context(), trace)), attempt
}

type responsesAttemptKey struct{}

func (attempt *responsesAttempt) streamContext(ctx context.Context) context.Context {
	if attempt == nil {
		return ctx
	}
	return context.WithValue(ctx, responsesAttemptKey{}, attempt)
}

func (attempt *responsesAttempt) now() *int64 {
	value := time.Since(attempt.sample.origin).Microseconds()
	return &value
}

func (attempt *responsesAttempt) received(resp *http.Response, err error) {
	if attempt == nil {
		return
	}
	if resp != nil {
		attempt.mu.Lock()
		attempt.headers, attempt.status = attempt.now(), resp.StatusCode
		attempt.mu.Unlock()
	}
	if err != nil || resp == nil {
		attempt.finish("transport_error")
	} else if resp.StatusCode >= 400 {
		attempt.finish("http_error")
	}
}

func (attempt *responsesAttempt) observe(kind string, data []byte) {
	if attempt == nil {
		return
	}
	switch kind {
	case "response.output_text.delta":
		if attempt.text == nil {
			delta := gjson.GetBytes(data, "delta")
			if delta.Type == gjson.String && delta.Str != "" && gjson.ValidBytes(data) {
				attempt.text = attempt.now()
			}
		}
	case "response.completed", "response.done":
		attempt.terminalOK = true
	case "response.failed", "response.incomplete", "response.canceled", "response.cancelled", "error":
		attempt.terminalError = true
	}
}

func (attempt *responsesAttempt) streamEnd(err error) {
	if attempt == nil {
		return
	}
	switch {
	case err != nil || attempt.terminalError || !attempt.terminalOK:
		attempt.finish("stream_error")
	case attempt.text == nil:
		attempt.finish("completed_no_text")
	default:
		attempt.finish("completed_text")
	}
}

func (attempt *responsesAttempt) finish(outcome string) {
	if attempt == nil {
		return
	}
	attempt.mu.Lock()
	defer attempt.mu.Unlock()
	if attempt.closed {
		return
	}
	attempt.closed = true
	attempt.logLocked(outcome)
}

func (attempt *responsesAttempt) logLocked(outcome string) {
	logger.L().Info("responses.http.attempt",
		zap.String("sample_id", attempt.sample.id), zap.String("request_id_sha256", attempt.sample.requestHash),
		zap.Int("attempt", attempt.number), zap.String("route", attempt.route), zap.Bool("passthrough", attempt.pass),
		zap.Int("wire", attempt.wire),
		zap.Int("got_conn_count", attempt.connections), zap.Boolp("reused", attempt.reused), zap.Boolp("was_idle", attempt.idle),
		zap.Int("status", attempt.status), zap.String("outcome", outcome), zap.Int64("start_us", attempt.start),
		zap.Int64p("got_conn_us", attempt.got), zap.Int64p("wrote_request_us", attempt.wrote),
		zap.Int64p("headers_us", attempt.headers), zap.Int64p("upstream_text_us", attempt.text))
}
