package service

import "strings"

func applyResponsesDeveloperPrefix(body map[string]any, model string) bool {
	input, _ := body["input"].([]any)
	changed := false
	for _, value := range input {
		if item, ok := value.(map[string]any); ok && item["role"] == "system" {
			item["role"] = "developer"
			changed = true
		}
	}
	if !isInstructionsEmpty(body) {
		return changed
	}
	if raw, exists := body["instructions"]; exists {
		if _, ok := raw.(string); !ok {
			return changed
		}
	}
	offset := 0
	for offset < len(input) {
		item, _ := input[offset].(map[string]any)
		if item["role"] != "developer" {
			break
		}
		if item["type"] == "additional_tools" {
			if _, ok := item["tools"].([]any); ok {
				offset++
				continue
			}
		}
		if item["type"] == nil || item["type"] == "message" {
			if text, ok := extractLosslessTextFromContent(item["content"]); ok && strings.TrimSpace(text) != "" {
				return changed
			}
		}
		break
	}
	switch value := body["input"].(type) {
	case string:
		input = []any{map[string]any{"role": "user", "type": "message", "content": value}}
	case nil, []any:
	default:
		return changed
	}
	prefix := map[string]any{"type": "message", "role": "developer", "content": defaultCodexSynthInstructions(model)}
	withPrefix := make([]any, 0, len(input)+1)
	withPrefix = append(withPrefix, input[:offset]...)
	withPrefix = append(withPrefix, prefix)
	body["input"] = append(withPrefix, input[offset:]...)
	body["instructions"] = ""
	return true
}
