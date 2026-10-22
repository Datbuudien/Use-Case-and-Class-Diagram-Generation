package com.umlcollab.stats.domain;

/**
 * What came of the model calls of a period, for one model or for all of them ({@code model} null), read from the
 * event rows because none of it can be summed per day.
 *
 * <p>Latency percentiles are computed by Postgres' {@code percentile_cont} (linear interpolation between the two
 * nearest values) over the calls that a model really answered: status ok and not served from LiteLLM's cache. A call
 * that failed fast or came from the cache would only make the model look quicker than it is. They are null when no
 * call qualifies.
 *
 * @param calls every call, whatever came of it
 * @param errors calls that ended in error or timeout
 * @param repairs calls of a repair round ({@code attempt > 0})
 * @param fallbacks calls that LiteLLM answered with the fallback model
 * @param cacheHits calls answered from LiteLLM's cache
 * @param tokensIn tokens in, without cache hits
 * @param tokensOut tokens out, without cache hits
 * @param latencySamples how many calls the percentiles are computed from
 */
public record CallStats(String model, long calls, long errors, long repairs, long fallbacks, long cacheHits,
		long tokensIn, long tokensOut, long latencySamples, Double latencyP50Ms, Double latencyP95Ms) {
}
