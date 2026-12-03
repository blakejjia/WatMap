import 'package:flutter/material.dart';
import 'package:watmap/backend/services/github_issue_service.dart';
import 'package:watmap/main.dart';

part 'components/input_field.dart';

class MessageUsPage extends StatelessWidget {
  const MessageUsPage({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("Message us")),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            padding: const EdgeInsets.all(16.0),
            children: const [
              Text(
                "If you have any feedback, bug report, or suggestion, fill out the form below to open a prefilled GitHub issue on blakejjia/WatMap.",
                style: TextStyle(fontSize: 16.0),
              ),
              SizedBox(height: 16),
              _InputField(),
            ],
          ),
        ),
      ),
    );
  }
}
