import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:watmap/frontend/pages/settings_page/pages/message_us/message_us_page.dart';
import 'package:watmap/frontend/pages/settings_page/pages/report_route/report_route_page.dart';

part 'components/group_tile.dart';
part 'components/info_view.dart';

class SettingsPage extends StatelessWidget {
  const SettingsPage({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            children: [
              SizedBox(
                height: 200,
                child: Center(
                  child: Text(
                    "settings",
                    style: Theme.of(context).textTheme.displaySmall,
                  ),
                ),
              ),
              // ========== report ============
              GroupedTile(
                children: [
                  InkWell(
                    onTap: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (context) => const ReportRoutePage(),
                        ),
                      );
                    },
                    child: const ListTile(
                      leading: Icon(Icons.add_location_alt),
                      title: Text("Tell us an undiscovered route"),
                      subtitle: Text("Opens a prefilled GitHub issue"),
                    ),
                  ),
                ],
              ),
              // ========== about ============
              const SizedBox(height: 20),
              GroupedTile(
                children: [
                  InkWell(
                    onTap: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (context) => const InfoView(),
                        ),
                      );
                    },
                    child: const ListTile(
                      leading: Icon(Icons.info_outline),
                      title: Text("Software information"),
                    ),
                  ),
                  InkWell(
                    onTap: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (context) => const MessageUsPage(),
                        ),
                      );
                    },
                    child: const ListTile(
                      leading: Icon(Icons.message),
                      title: Text("Send us a message"),
                      subtitle: Text("Opens a GitHub issue"),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
