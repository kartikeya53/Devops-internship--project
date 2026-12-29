# Cloudflare edge rules. The app stack itself is defined in docker-compose.yml.
# NOT APPLIED: written for review; needs a Cloudflare zone you own.
terraform {
  required_providers {
    cloudflare = { source = "cloudflare/cloudflare", version = "~> 4.40" }
  }
}

variable "cloudflare_api_token" {
  type      = string
  sensitive = true
}
variable "zone_id" { type = string }

provider "cloudflare" { api_token = var.cloudflare_api_token }

resource "cloudflare_ruleset" "rate_limit" {
  zone_id = var.zone_id
  name    = "genqueue rate limit"
  kind    = "zone"
  phase   = "http_ratelimit"
  rules {
    description = "Throttle API bursts per IP"
    expression  = "(starts_with(http.request.uri.path, \"/api/\"))"
    action      = "block"
    ratelimit {
      characteristics     = ["ip.src", "cf.colo.id"]
      period              = 10
      requests_per_period = 50
      mitigation_timeout  = 10
    }
  }
}

resource "cloudflare_ruleset" "custom" {
  zone_id = var.zone_id
  name    = "genqueue custom rules"
  kind    = "zone"
  phase   = "http_request_firewall_custom"
  rules {
    description = "Never expose metrics"
    expression  = "(http.request.uri.path eq \"/metrics\")"
    action      = "block"
  }
  rules {
    description = "Challenge scripted clients on pages"
    expression  = "(not starts_with(http.request.uri.path, \"/api/\") and (http.user_agent eq \"\" or lower(http.user_agent) contains \"python\" or lower(http.user_agent) contains \"scrapy\"))"
    action      = "managed_challenge"
  }
}
