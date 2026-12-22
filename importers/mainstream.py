# 主流套餐定义（模真真 slug -> 家族关键词）
MAIN = {
 'chatgpt': ['subscription-chatgpt-web-chatgpt-go','subscription-chatgpt-web-chatgpt-plus','subscription-chatgpt-web-chatgpt-pro-100','subscription-chatgpt-web-chatgpt-pro-200','subscription-chatgpt-web-chatgpt-pro-500'],
 'claude': ['subscription-claude-web-claude-pro','subscription-claude-web-claude-max','subscription-claude-web-claude-ultra'],
 'gemini': ['subscription-gemini-web-google-ai-plus','subscription-gemini-web-google-ai-pro','subscription-gemini-web-google-ai-ultra-5x','subscription-gemini-web-google-ai-ultra-20x'],
 'cursor': ['cursor-ultra','cursor-x-plus-cursor','cursor-x-premium-cursor','cursor-x-super-cursor'],
 'kimi': ['kimi-code-plus','kimi-code-pro','kimi-code-max','kimi-code-ultra'],
 'glm': ['subscription-glm-web-glm-lite','subscription-glm-web-glm-pro','subscription-glm-web-glm-max','subscription-glm-web-lite','subscription-glm-web-pro','subscription-glm-web-max'],
 'minimax_cn': ['minimax-token-plan-cn-go','minimax-token-plan-cn-explore','minimax-token-plan-cn-build','minimax-token-plan-cn-scale'],
 'minimax_intl': ['minimax-token-plan-go','minimax-token-plan-explore','minimax-token-plan-build','minimax-token-plan-scale'],
 'bailian': ['aliyun-bailian-lite','aliyun-bailian-essential','aliyun-bailian-standard','aliyun-bailian-pro'],
}
KEYWORD = {'chatgpt':'ChatGPT 官网','claude':'Claude 官网','gemini':'Gemini 官网','cursor':'Cursor','kimi':'Kimi Code',
           'glm':'GLM 官网','minimax_cn':'MiniMax M Plan（中国）','minimax_intl':'MiniMax M Plan（国际）','bailian':'阿里·百炼'}
SLUG2FAM = {s:f for f,ss in MAIN.items() for s in ss}
