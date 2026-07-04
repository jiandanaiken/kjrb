#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
科技新闻日报聚合系统 - 使用多个免费信息源
收集全球科技新闻，按重要度排序，生成日报
支持中英文混合新闻源 + 自动翻译
"""

import os
import json
import requests
import feedparser
from datetime import datetime, timedelta
from typing import List, Dict, Set, Tuple
from collections import defaultdict
import time
from dotenv import load_dotenv

load_dotenv()

class TranslationHelper:
    """翻译辅助类 - 使用 Google Translate API"""
    
    def __init__(self):
        self.cache = {}
        self.translator_available = False
        try:
            from google.cloud import translate_v2
            self.translator = translate_v2.Client()
            self.translator_available = True
            print("✅ Google Translate API 已就绪")
        except:
            try:
                import translators
                self.trans = translators
                self.translator_available = True
                print("✅ 在线翻译服务已就绪")
            except:
                print("⚠️ 翻译服务不可用，将使用简单翻译")
                self.translator_available = False
    
    def detect_language(self, text: str) -> str:
        """检测文本语言"""
        if not text:
            return 'unknown'
        
        # 简单的中文检测
        chinese_count = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
        
        if chinese_count / len(text) > 0.3:  # 超过30%是中文字符
            return 'zh'
        else:
            return 'en'
    
    def translate(self, text: str, target_lang: str = 'zh') -> str:
        """翻译文本"""
        if not text:
            return text
        
        # 检查缓存
        cache_key = f"{text[:50]}_{target_lang}"
        if cache_key in self.cache:
            return self.cache[cache_key]
        
        try:
            # 尝试使用在线翻译服务
            translated = self._translate_online(text, target_lang)
            self.cache[cache_key] = translated
            return translated
        except:
            # 降级方案：返回原文
            return text
    
    def _translate_online(self, text: str, target_lang: str) -> str:
        """使用在线翻译服务"""
        try:
            # 使用免费的翻译API
            from translators import google
            result = google(text, from_language='en', to_language='zh')
            return result if result else text
        except:
            try:
                # 备用方案：使用更简单的 API
                url = "https://api.mymemory.translated.net/get"
                params = {
                    'q': text[:500],  # API 限制
                    'langpair': f'en|{target_lang}'
                }
                response = requests.get(url, params=params, timeout=5)
                if response.status_code == 200:
                    result = response.json()
                    if result['responseStatus'] == 200:
                        return result['responseData']['translatedText']
            except:
                pass
            
            return text


class NewsAggregator:
    """新闻聚合器 - 支持多个信息源"""
    
    # RSS 源配置（最稳定的科技新闻源）
    RSS_FEEDS = {
        '国际学术/科学': [
            ('Nature', 'https://www.nature.com/nature.rss'),
            ('Science Magazine', 'https://www.science.org/action/showFeed?type=etoc&feed=rss'),
            ('ArXiv - AI/ML', 'https://arxiv.org/list/cs.AI/rss'),
            ('ArXiv - Physics', 'https://arxiv.org/list/physics.gen-ph/rss'),
            ('Phys.org', 'https://phys.org/rss-feed/'),
            ('ScienceDaily', 'https://www.sciencedaily.com/rss/all.xml'),
        ],
        '国际工程/技术': [
            ('IEEE Spectrum', 'https://spectrum.ieee.org/feed/rss'),
            ('MIT News', 'https://news.mit.edu/rss/feed.xml'),
            ('Stanford News', 'https://news.stanford.edu/news_type/research/feed/'),
        ],
        '国际科技媒体': [
            ('TechCrunch', 'https://techcrunch.com/feed/'),
            ('The Verge', 'https://www.theverge.com/rss/index.xml'),
            ('Hacker News', 'https://news.ycombinator.com/rss'),
        ],
        '国际综合新闻': [
            ('BBC Science', 'http://feeds.bbc.co.uk/news/science_and_environment/rss.xml'),
            ('Reuters Technology', 'https://www.reutersagency.com/feed/?taxonomy=best-topics&clientId=51&redirectTo=https%3A%2F%2Fwww.reuters.com'),
        ],
        '中文科技媒体': [
            ('36氪', 'https://www.36kr.com/feed'),
            ('机器之心', 'https://www.jiqizhixin.com/rss'),
            ('InfoQ', 'https://www.infoq.cn/feed'),
        ],
        '中文科学资讯': [
            ('科学网新闻', 'http://news.sciencenet.cn/rss.xml'),
            ('果壳网', 'https://www.guokr.com/rss/'),
            ('新浪科技', 'https://feed.sina.com.cn/tech/rss/techweb_pure.xml'),
        ]
    }
    
    def __init__(self):
        self.articles = []
        self.seen_titles: Set[str] = set()
        self.translator = TranslationHelper()
        
        # 新闻分类映射（支持中英文） - 已移除 “生物” 与 “医疗” 两类
        self.categories = {
            'AI': ['artificial intelligence', 'machine learning', 'deep learning', 'neural network', 
                   'GPT', 'ChatGPT', 'LLM', 'transformer', 'neural', 'algorithm', 'ai', '人工智能', 
                   '机器学习', '深度学习', '神经网络', 'ChatGPT', 'GPT'],
            '机器人': ['robot', 'robotics', 'autonomous', 'drone', 'automation', '机器人', '自动化', '无人机'],
            '基础科学': ['physics', 'chemistry', 'biology', 'quantum', '量子', '科学', 'science',
                       'breakthrough', 'discovery', '突破', '发现', '科研'],
            '物理': ['particle', 'relativity', 'cosmology', 'astrophysics', 'dark matter', 'quantum',
                    'photon', 'electron', 'physics', '物理', '粒子', '宇宙', '黑洞'],
            '化学': ['chemistry', 'chemical', 'molecule', 'compound', 'material', '化学', '分子', '材料'],
            '航空航天': ['space', 'aerospace', 'satellite', 'NASA', 'SpaceX', 'astronaut', '火箭',
                       'spacecraft', 'orbit', 'mission', '航天', '航空', '卫星', '太空'],
            '心理学': ['psychology', 'mental health', 'neuroscience', 'brain', 'cognitive',
                     '心理', '神经', '大脑', '认知'],
            '社会学': ['social', 'sociology', 'human behavior', 'society', '社会', '人文'],
            '信息工程': ['computer', 'software', 'technology', 'cybersecurity', 'data', 
                       'internet', 'cloud', 'network', '计算机', '软件', '安全', '互联网', '云计算'],
        }
    
    def fetch_rss_feeds(self) -> List[Dict]:
        """从 RSS 源获取新闻"""
        articles = []
        total_feeds = sum(len(feeds) for feeds in self.RSS_FEEDS.values())
        processed = 0
        
        for category, feeds in self.RSS_FEEDS.items():
            print(f"\n📚 {category}:")
            
            for feed_name, feed_url in feeds:
                processed += 1
                try:
                    print(f"  ⏳ [{processed}/{total_feeds}] 读取 {feed_name}...", end=' ', flush=True)
                    
                    # 解析 RSS 源
                    feed = feedparser.parse(feed_url)
                    
                    if feed.bozo:
                        print(f"⚠️ 解析警告")
                        continue
                    
                    entries_count = 0
                    for entry in feed.entries[:10]:  # 每个源取前10条
                        try:
                            title = entry.get('title', '').strip()
                            
                            # 去重
                            if not title or title in self.seen_titles:
                                continue
                            
                            self.seen_titles.add(title)
                            
                            # 提取信息
                            link = entry.get('link', '')
                            summary = entry.get('summary', '')
                            
                            # 清理 HTML 标签
                            if '<' in summary:
                                import re
                                summary = re.sub('<[^<]+?>', '', summary)
                            
                            summary = summary[:300].strip()
                            
                            # 获取发布时间
                            pub_date = entry.get('published', '')
                            
                            # 检测原始语言
                            original_lang = self.translator.detect_language(title)
                            
                            article = {
                                'title': title,
                                'url': link,
                                'description': summary,
                                'source': {'name': feed_name},
                                'published_at': pub_date,
                                'category': '',
                                'importance': 0,
                                'original_lang': original_lang,
                                'translated_title': title,
                                'translated_description': summary,
                            }
                            
                            articles.append(article)
                            entries_count += 1
                        except Exception as e:
                            continue
                    
                    if entries_count > 0:
                        print(f"✓ {entries_count} 条")
                    else:
                        print(f"✗ 无有效条目")
                    
                    # 控制请求频率
                    time.sleep(0.5)
                    
                except Exception as e:
                    print(f"✗ 错误: {str(e)[:50]}")
                    continue
        
        return articles
    
    def fetch_reddit_science(self) -> List[Dict]:
        """从 Reddit r/science 获取热门科技新闻"""
        articles = []
        
        try:
            print("\n🔗 Reddit r/science:")
            print("  ⏳ 读取热门话题...", end=' ', flush=True)
            
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/91.0.4472.124'
            }
            
            # 获取 Reddit 热门帖子
            url = 'https://www.reddit.com/r/science/hot.json?limit=30'
            response = requests.get(url, headers=headers, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                entries_count = 0
                
                for post in data['data']['children'][:15]:
                    try:
                        post_data = post['data']
                        title = post_data.get('title', '').strip()
                        
                        if not title or title in self.seen_titles:
                            continue
                        
                        self.seen_titles.add(title)
                        
                        original_lang = self.translator.detect_language(title)
                        
                        article = {
                            'title': title,
                            'url': f"https://reddit.com{post_data.get('permalink', '')}",
                            'description': post_data.get('selftext', '')[:300],
                            'source': {'name': 'Reddit - r/science'},
                            'published_at': '',
                            'category': '',
                            'importance': 0,
                            'original_lang': original_lang,
                            'translated_title': title,
                            'translated_description': post_data.get('selftext', '')[:300],
                        }
                        
                        articles.append(article)
                        entries_count += 1
                    except:
                        continue
                
                print(f"✓ {entries_count} 条")
            else:
                print(f"✗ 失败 (HTTP {response.status_code})")
                
        except Exception as e:
            print(f"✗ 错误: {str(e)[:50]}")
        
        return articles
    
    def translate_articles(self, articles: List[Dict]) -> List[Dict]:
        """翻译英文文章"""
        print("\n🌐 翻译英文新闻中...")
        translated_count = 0
        
        for article in articles:
            if article.get('original_lang') == 'en':
                try:
                    # 翻译标题
                    translated_title = self.translator.translate(article['title'], 'zh-CN')
                    if translated_title and translated_title != article['title']:
                        article['translated_title'] = translated_title
                        translated_count += 1
                    
                    # 翻译描述
                    if article.get('description'):
                        translated_desc = self.translator.translate(article['description'][:200], 'zh-CN')
                        if translated_desc:
                            article['translated_description'] = translated_desc
                except:
                    pass
        
        print(f"  ✓ 完成翻译 ({translated_count} 篇)")
        return articles
    
    def categorize_article(self, title: str, description: str = '') -> str:
        """根据标题和描述分类文章"""
        text = (title + ' ' + description).lower()
        
        # 按权重排序分类
        category_weights = defaultdict(int)
        
        for category, keywords in self.categories.items():
            for keyword in keywords:
                if keyword.lower() in text:
                    category_weights[category] += 1
        
        if category_weights:
            return max(category_weights, key=category_weights.get)
        
        return '信息工程'  # 默认分类
    
    def calculate_importance(self, article: Dict) -> int:
        """计算新闻重要性评分 (1-100)"""
        score = 50  # 基础分
        
        title = article.get('title', '').lower()
        description = article.get('description', '').lower()
        source_name = article.get('source', {}).get('name', '').lower()
        
        # 权威源加分
        authority_boost = {
            'nature': 20,
            'science': 18,
            'ieee': 15,
            'arxiv': 12,
            'mit': 12,
            'stanford': 10,
            'nasa': 12,
            'spacex': 10,
            '36氪': 10,
            '机器之心': 12,
            'infoq': 10,
            '科学网': 12,
            '果壳': 8,
        }
        
        for source, boost in authority_boost.items():
            if source in source_name:
                score += boost
                break
        
        # 关键词加分
        important_keywords = {
            'breakthrough': 15, '突破': 15,
            'discover': 12, '发现': 12,
            'first': 10, '首次': 10, '首个': 10,
            'new': 5, '新': 5, '最新': 8,
            'record': 8, '记录': 8,
            'revolutionary': 12, '革命': 12,
            'award': 10, '获奖': 10, '获得': 5,
            'nobel': 20, '诺贝尔': 20,
        }
        
        for keyword, points in important_keywords.items():
            if keyword in title:
                score += points
                break
        
        # 时间权重（最近的新闻加分）
        try:
            if article.get('published_at'):
                score += 5
        except:
            pass
        
        return min(score, 100)
    
    def fetch_and_aggregate(self) -> List[Dict]:
        """获取并聚合新闻"""
        print("\n" + "="*60)
        print("科技新闻日报系统 - 聚合中")
        print("="*60)
        print(f"开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        
        all_articles = []
        
        # 从 RSS 源获取
        rss_articles = self.fetch_rss_feeds()
        all_articles.extend(rss_articles)
        
        # 从 Reddit 获取
        reddit_articles = self.fetch_reddit_science()
        all_articles.extend(reddit_articles)
        
        print(f"\n📊 总共获取: {len(all_articles)} 条新闻")
        
        # 翻译英文新闻
        all_articles = self.translate_articles(all_articles)
        
        # 为每条新闻计算分类和重要性
        for article in all_articles:
            article['category'] = self.categorize_article(
                article.get('title', ''),
                article.get('description', '')
            )
            article['importance'] = self.calculate_importance(article)
        
        # 按重要度排序并限制为20条
        all_articles.sort(key=lambda x: x['importance'], reverse=True)
        self.articles = all_articles[:20]
        
        print(f"✓ 选出重要度最高的 {len(self.articles)} 条新闻")
        
        return self.articles
    
    def generate_html_report(self) -> str:
        """生成 HTML 格式的报告"""
        today = datetime.now().strftime('%Y年%m月%d日')
        
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                * {{ margin: 0; padding: 0; box-sizing: border-box; }}
                body {{ 
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Microsoft YaHei', 'PingFang SC', sans-serif;
                    line-height: 1.6; 
                    color: #333;
                    background: #f5f5f5;
                }}
                .container {{ max-width: 900px; margin: 0 auto; padding: 20px; }}
                .header {{ 
                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                    color: white;
                    padding: 30px;
                    border-radius: 8px;
                    margin-bottom: 30px;
                    box-shadow: 0 4px 6px rgba(0,0,0,0.1);
                }}
                .header h1 {{ font-size: 32px; margin-bottom: 10px; }}
                .header p {{ opacity: 0.95; font-size: 16px; }}
                .news-item {{ 
                    background: white;
                    border-left: 5px solid #667eea;
                    padding: 20px;
                    margin-bottom: 20px;
                    border-radius: 4px;
                    box-shadow: 0 2px 4px rgba(0,0,0,0.05);
                    transition: box-shadow 0.3s;
                }}
                .news-item:hover {{ box-shadow: 0 4px 12px rgba(0,0,0,0.1); }}
                .news-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }}
                .category {{ 
                    display: inline-block;
                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                    color: white;
                    padding: 5px 12px;
                    border-radius: 20px;
                    font-size: 13px;
                    font-weight: 500;
                }}
                .importance {{ 
                    color: #e74c3c;
                    font-weight: bold;
                    font-size: 14px;
                }}
                .title {{ 
                    font-size: 18px;
