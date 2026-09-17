package com.umlcollab.project.infra.amqp;

import com.umlcollab.project.config.AppProperties;
import org.springframework.amqp.core.ExchangeBuilder;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.amqp.support.converter.JacksonJsonMessageConverter;
import org.springframework.amqp.support.converter.MessageConverter;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/** One durable topic exchange carries every event of the platform; consumers bind their own queues to it. */
@Configuration(proxyBeanMethods = false)
class RabbitConfig {

	@Bean
	TopicExchange umlEventsExchange(AppProperties properties) {
		return ExchangeBuilder.topicExchange(properties.events().exchange()).durable(true).build();
	}

	@Bean
	MessageConverter jsonMessageConverter() {
		return new JacksonJsonMessageConverter();
	}
}
