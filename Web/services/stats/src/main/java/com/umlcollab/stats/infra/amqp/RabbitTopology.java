package com.umlcollab.stats.infra.amqp;

import com.umlcollab.stats.config.AppProperties;
import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.DirectExchange;
import org.springframework.amqp.core.ExchangeBuilder;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.QueueBuilder;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * The stats queue and its dead letter queue. This service owns both; the exchange is shared, and declaring it here
 * too (with the publishers' exact settings) is what lets this service start first. Once declared the queues are
 * durable, so events published while the service is down wait for it instead of being dropped by the exchange.
 */
@Configuration(proxyBeanMethods = false)
class RabbitTopology {

	@Bean
	TopicExchange umlEventsExchange(AppProperties properties) {
		return ExchangeBuilder.topicExchange(properties.events().exchange()).durable(true).build();
	}

	@Bean
	DirectExchange deadLetterExchange(AppProperties properties) {
		return ExchangeBuilder.directExchange(properties.events().deadLetterExchange()).durable(true).build();
	}

	@Bean
	Queue statsQueue(AppProperties properties) {
		AppProperties.Events events = properties.events();
		return QueueBuilder.durable(events.queue())
			.deadLetterExchange(events.deadLetterExchange())
			.deadLetterRoutingKey(events.deadLetterQueue())
			.build();
	}

	@Bean
	Queue deadLetterQueue(AppProperties properties) {
		return QueueBuilder.durable(properties.events().deadLetterQueue()).build();
	}

	@Bean
	Binding usageBinding(Queue statsQueue, TopicExchange umlEventsExchange) {
		return BindingBuilder.bind(statsQueue).to(umlEventsExchange).with("usage.#");
	}

	@Bean
	Binding jobBinding(Queue statsQueue, TopicExchange umlEventsExchange) {
		return BindingBuilder.bind(statsQueue).to(umlEventsExchange).with("ai.job.#");
	}

	@Bean
	Binding deadLetterBinding(Queue deadLetterQueue, DirectExchange deadLetterExchange, AppProperties properties) {
		return BindingBuilder.bind(deadLetterQueue).to(deadLetterExchange).with(properties.events().deadLetterQueue());
	}
}
